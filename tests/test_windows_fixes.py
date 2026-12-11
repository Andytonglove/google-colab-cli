"""Regression tests for Windows console, transfer, proxy and credential handling."""

import io
from pathlib import Path
from unittest.mock import Mock

import pytest
from requests import Timeout
import typer

from colab_cli_win.commands import automation, files, ssh
from colab_cli_win import repl


@pytest.mark.parametrize("error", [Timeout(), FileNotFoundError("local file vanished")])
def test_edit_download_failure_aborts(mocker, error):
    client = mocker.patch.object(files, "ContentsClient").return_value
    client.download.side_effect = error
    editor = mocker.patch.object(files.click, "edit")
    with pytest.raises(typer.Exit):
        files.edit("session", "existing.py")
    editor.assert_not_called()
    client.upload.assert_not_called()


def test_edit_creates_missing_remote_file(mocker):
    client = mocker.patch.object(files, "ContentsClient").return_value
    client.download.side_effect = files.RemoteFileNotFoundError()
    mocker.patch.object(
        files.click,
        "edit",
        side_effect=lambda filename: Path(filename).write_text("hello"),
    )
    files.edit("session", "new.py")
    client.upload.assert_called_once()


def test_bom_public_key(tmp_path):
    pub = tmp_path / "key.pub"
    pub.write_text("ssh-ed25519 test", encoding="utf-8-sig")
    assert ssh._resolve_pubkey(str(pub)) == "ssh-ed25519 test"


def test_missing_ssh_client(mocker, capsys):
    mocker.patch.object(ssh.subprocess, "call", side_effect=FileNotFoundError())
    with pytest.raises(typer.Exit):
        ssh._call_ssh(["ssh", "example"])
    assert "OpenSSH" in capsys.readouterr().err


def test_proxy_scheme_and_bypass(monkeypatch):
    for key in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv(key.upper(), raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "socks5h://user:p%40ss@localhost:1088")
    options = ssh._proxy_options("wss://example.org/ssh")
    assert options == dict(
        proxy_type="socks5h",
        http_proxy_host="localhost",
        http_proxy_port=1088,
        http_proxy_auth=("user", "p@ss"),
    )
    monkeypatch.setenv("NO_PROXY", ".example.org")
    assert ssh._proxy_options("wss://runtime.example.org/ssh")["http_no_proxy"] == ["*"]


def test_drive_console_and_eof(mocker, monkeypatch):
    monkeypatch.setattr(automation.sys, "platform", "win32")
    opened = mocker.patch("builtins.open", mocker.mock_open(read_data="\n"))
    assert automation._confirm_drive_auth()
    opened.assert_called_once_with("CONIN$")
    opened.side_effect = OSError()
    monkeypatch.setattr(automation.sys, "stdin", io.StringIO(""))
    assert not automation._confirm_drive_auth()


def test_repl_without_console_buffer(mocker, monkeypatch):
    from colab_cli_win.repl import NoConsoleScreenBufferError

    shell = repl.ColabREPL(Mock())
    mocker.patch.object(repl, "PromptSession", side_effect=NoConsoleScreenBufferError())
    monkeypatch.setattr(repl.sys, "stdin", io.StringIO("6 * 7\n/quit\n"))
    execute = mocker.patch.object(shell, "execute")
    shell.run()
    execute.assert_called_once_with("6 * 7")
    shell.runtime.stop.assert_called_once()


def test_large_token_atomic_replacement_and_logout(tmp_path):
    from colab_cli_win.windows_keyring import WindowsTokenStore

    values = {}
    backend = Mock()
    backend.get_password.side_effect = lambda s, u: values.get((s, u))

    def save(s, u, value):
        assert len(value.encode("utf-16-le")) <= 2560
        values[s, u] = value

    backend.set_password.side_effect = save
    backend.delete_password.side_effect = lambda s, u: values.pop((s, u))
    store = WindowsTokenStore(backend, "test", "user", tmp_path / "auth.lock")
    store.set("old")
    large = "🙂" * 2400
    store.set(large)
    assert store.get() == large

    def fail_publish(s, u, value):
        if s == "test":
            raise OSError("commit failed")
        save(s, u, value)

    backend.set_password.side_effect = fail_publish
    with pytest.raises(OSError):
        store.set(large + "more")
    assert store.get() == large
    backend.set_password.side_effect = save
    store.set("short")
    assert store.get() == "short"
    store.set(large)
    store.delete()
    assert values == {}


def test_proxy_rm_releases_if_handshake_fails(mocker):
    stop = mocker.patch.object(ssh, "_stop_session")
    mocker.patch.object(ssh, "_install_rm_signal_handlers")
    mocker.patch.object(ssh, "_resolve_pubkey", return_value="test")
    mocker.patch.object(ssh, "_build_ws_url", return_value="ws://localhost/")
    mocker.patch.object(ssh, "_connect_websocket", side_effect=typer.Exit(1))
    session = Mock()
    session.name = "test"
    with pytest.raises(typer.Exit):
        ssh._run_proxy_bridge(session, None, True)
    stop.assert_called_once_with("test")


def test_long_token_readers_never_mix_concurrent_writes(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from colab_cli_win.windows_keyring import WindowsTokenStore

    values = {}
    backend = Mock()
    backend.get_password.side_effect = lambda service, user: values.get(service)
    backend.set_password.side_effect = lambda service, user, value: values.update(
        {service: value}
    )
    backend.delete_password.side_effect = lambda service, user: values.pop(service)

    def open_store():
        return WindowsTokenStore(backend, "test", "user", tmp_path / "keyring.lock")

    tokens = [str(i) * 3000 for i in range(6)]
    open_store().set(tokens[0])

    def rotate(token):
        store = open_store()
        store.set(token)
        return store.get()

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(value in tokens for value in pool.map(rotate, tokens))
    open_store().delete()
    assert not values


@pytest.mark.parametrize(
    "proxies, port",
    [
        ({"http": "http://localhost:8888"}, 8888),
        ({"https": "localhost:8889"}, 8889),
        ({"https": "localhost:8889", "http": "localhost:8888"}, 8889),
    ],
)
def test_wss_proxy_fallback_and_bare_host(mocker, proxies, port):
    mocker.patch.object(ssh, "getproxies", return_value=proxies)
    mocker.patch.object(ssh, "should_bypass_proxies", return_value=False)
    options = ssh._proxy_options("wss://runtime.example/ssh")
    assert (options["proxy_type"], options["http_proxy_port"]) == ("http", port)


def test_logout_with_missing_middle_chunk(tmp_path):
    from colab_cli_win.windows_keyring import WindowsTokenStore

    values = {}
    backend = Mock()
    backend.get_password.side_effect = lambda s, u: values.get(s)
    backend.set_password.side_effect = lambda s, u, v: values.update({s: v})
    backend.delete_password.side_effect = lambda s, u: values.pop(s)
    store = WindowsTokenStore(backend, "fixture", "user", tmp_path / "lock")
    # An older installation has a manifest but no per-bank bookkeeping.
    values["fixture"] = store.PREFIX + "a:6"
    for index in (0, 2, 3, 4, 5):
        values[store._part("a", index)] = "fixture"
    store.delete()
    assert values == {}


def test_explicit_codepage_preserved_on_unencodable_output(monkeypatch, mocker):
    from colab_cli_win import cli

    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp936")
    monkeypatch.setenv("PYTHONIOENCODING", "cp936")
    monkeypatch.setattr(cli.sys, "platform", "win32")
    monkeypatch.setattr(cli.sys, "stdout", stream)
    monkeypatch.setattr(cli.sys, "stderr", io.StringIO())
    mocker.patch.object(cli, "app", side_effect=lambda: print(chr(0x1F642)))
    cli.main()
    stream.flush()
    assert stream.buffer.getvalue().strip() == b"?"


def test_foreground_ssh_leaves_ctrl_c_to_child(monkeypatch, mocker):
    import signal
    from colab_cli_win.commands import ssh

    old = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(ssh.sys, "platform", "win32")

    def foreground(args):
        current = signal.getsignal(signal.SIGINT)
        assert callable(current) and current != old
        current(signal.SIGINT, None)
        return 7

    mocker.patch.object(ssh.subprocess, "call", side_effect=foreground)
    assert ssh._call_ssh(["ssh", "example"]) == 7
    assert signal.getsignal(signal.SIGINT) == old


def test_repl_fallback_keeps_multiline_input_together(monkeypatch, mocker):
    shell = repl.ColabREPL(Mock())
    mocker.patch.object(
        repl, "PromptSession", side_effect=repl.NoConsoleScreenBufferError()
    )
    monkeypatch.setattr(
        repl.sys,
        "stdin",
        io.StringIO("for i in range(3):\n    print(i)\n\n%time 1+1\n/quit\n"),
    )
    execute = mocker.patch.object(shell, "execute")
    shell.run()
    assert [c.args[0] for c in execute.call_args_list] == [
        "for i in range(3):\n    print(i)",
        "%time 1+1",
    ]


def test_undecodable_pipe_fails_before_execution(monkeypatch):
    from colab_cli_win.commands import execution

    monkeypatch.setattr(execution.sys, "platform", "win32")
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    monkeypatch.setattr(
        execution.sys,
        "stdin",
        io.TextIOWrapper(io.BytesIO(bytes([255])), encoding="ascii"),
    )
    with pytest.raises(typer.BadParameter, match="encoding"):
        execution._read_piped_code()

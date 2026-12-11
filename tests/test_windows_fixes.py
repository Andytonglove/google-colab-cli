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

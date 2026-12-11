# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import tempfile
import shutil
import unittest
from colab_cli_win.history import HistoryLogger


class TestHistory(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.logger = HistoryLogger(log_dir=self.test_dir)

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_log_and_get_history(self):
        self.logger.log_event("test-session", "session_created", {"variant": "DEFAULT"})
        self.logger.log_event(
            "test-session", "execution", {"code": "print(1)", "outputs": []}
        )

        history = self.logger.get_history("test-session")
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["event_type"], "session_created")
        self.assertEqual(history[1]["event_type"], "execution")
        self.assertEqual(history[1]["code"], "print(1)")

    def test_list_sessions(self):
        self.logger.log_event("s1", "event", {})
        self.logger.log_event("s2", "event", {})

        sessions = self.logger.list_sessions()
        self.assertIn("s1", sessions)
        self.assertIn("s2", sessions)
        self.assertEqual(len(sessions), 2)


if __name__ == "__main__":
    unittest.main()


def test_secret_history_and_legacy_exports(tmp_path):
    import json

    logger = HistoryLogger(str(tmp_path))
    secret = "private-fixture-value"
    events = [
        ("input_reply", {"value": secret}),
        (
            "execution",
            {"code": "report()", "outputs": [{"text": "SERVICE_API_KEY=" + secret}]},
        ),
        ("metadata", {"data": {"API_KEY": secret}}),
        ("drive_auth_needed", {"uri": "https://example.org/?state=" + secret}),
        (
            "execution",
            {
                "code": "os.environ['MY_API_KEY'] = " + repr(secret),
                "outputs": [{"output_type": "stream", "text": secret}],
            },
        ),
        ("automation_result", {"op": "auth", "outputs": [{"text": secret}]}),
        ("execution", {"code": "print(42)", "outputs": [{"text": "Bearer " + secret}]}),
    ]
    for kind, data in events:
        logger.log_event("new", kind, data)
    assert secret not in (tmp_path / "new.jsonl").read_text()
    (tmp_path / "old.jsonl").write_text(
        "".join(
            json.dumps({"event_type": kind, **data}) + "\n" for kind, data in events
        )
    )
    from colab_cli_win.converter import export_history

    legacy_events = logger.get_history("old")
    for ext in ("ipynb", "md", "jsonl", "txt"):
        destination = tmp_path / f"export.{ext}"
        export_history(legacy_events, "old", str(destination))
        exported = destination.read_text(encoding="utf-8")
        assert secret not in exported
        assert "print(42)" in exported
    assert logger.get_history("new")[-1]["code"] == "print(42)"


def test_no_history_for_sensitive_job(tmp_path, monkeypatch):
    monkeypatch.setenv("COLAB_CLI_NO_HISTORY", "1")
    HistoryLogger(str(tmp_path)).log_event(
        "private", "execution", {"code": "arbitrary sensitive data"}
    )
    assert not (tmp_path / "private.jsonl").exists()


def test_python_code_variable_survives_history(tmp_path):
    logger = HistoryLogger(str(tmp_path))
    logger.log_event(
        "test", "execution", {"code": "code=42", "outputs": [{"text": "42"}]}
    )
    (event,) = logger.get_history("test")
    assert event["code"] == "code=42"
    assert event["outputs"] == [{"text": "42"}]

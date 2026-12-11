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

import datetime
import json
import os
import re
from typing import Any, Dict, List

from colab_cli_win.redaction import redact_text
from colab_cli_win.state import get_log_directory, make_private, private_opener


# An execution that assigns a credential may echo an arbitrary (unprefixed)
# secret in stdout, a traceback or rich display data. Omit both payloads.
_CREDENTIAL_NAME = r"[\w-]*(?:token|(?:api|access|signing)[_-]?key|secret(?:[_-]?key)?|password|credential|private[_-]?key)"
_CREDENTIAL_KEY = re.compile(_CREDENTIAL_NAME, re.I)
_CREDENTIAL_ASSIGNMENT = re.compile(
    rf"""\b{_CREDENTIAL_NAME}['"]?\s*\]?\s*[:=]""", re.I
)


def _redact_values(value):
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [_redact_values(item) for item in value]
    if isinstance(value, dict):
        return {
            key: "REDACTED"
            if isinstance(key, str) and _CREDENTIAL_KEY.fullmatch(key)
            else _redact_values(item)
            for key, item in value.items()
        }
    return value


def _safe_event(event):
    event = dict(event)
    kind = event.get("event_type")
    if kind in {
        "stdin_request",
        "input_reply",
        "drive_auth_needed",
        "drive_auth_failed",
    }:
        for field in ("prompt", "value", "uri", "body"):
            if field in event:
                event[field] = "REDACTED"
    code = event.pop("code", None)
    if isinstance(code, str) and (
        _CREDENTIAL_ASSIGNMENT.search(code) or redact_text(code, source=True) != code
    ):
        code = "# Credential-bearing code omitted from history"
        if "outputs" in event:
            event["outputs"] = []
    if kind == "automation_result" and event.get("op") in {"auth", "drivemount"}:
        event["outputs"] = []
    event = _redact_values(event)
    if code is not None:
        event["code"] = code
    return event


class HistoryLogger:
    def __init__(self, log_dir: str | None = None):
        if log_dir is None:
            log_dir = os.path.join(get_log_directory(), "history")
        self.log_dir = os.path.expanduser(log_dir)
        os.makedirs(self.log_dir, exist_ok=True)
        for session_name in self.list_sessions():
            make_private(self._get_log_path(session_name))

    def _get_log_path(self, session_name: str) -> str:
        return os.path.join(self.log_dir, f"{session_name}.jsonl")

    def log_event(self, session_name: str, event_type: str, data: Dict[str, Any]):
        """
        Appends a structured event to the session's history file.

        event_types:
          - session_created
          - session_terminated
          - execution (code + outputs)
          - input_requested (stdin prompts/replies)
          - file_operation (ls, rm, upload, download)
          - automation (auth, install, drivemount)
        """
        if os.environ.get("COLAB_CLI_NO_HISTORY") == "1":
            return
        log_path = self._get_log_path(session_name)
        event = {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "event_type": event_type,
            **data,
        }
        with open(log_path, "a", encoding="utf-8", opener=private_opener) as f:
            f.write(json.dumps(_safe_event(event)) + "\n")

    def list_sessions(self) -> List[str]:
        if not os.path.exists(self.log_dir):
            return []
        return [f[:-6] for f in os.listdir(self.log_dir) if f.endswith(".jsonl")]

    def get_history(self, session_name: str) -> List[Dict[str, Any]]:
        log_path = self._get_log_path(session_name)
        if not os.path.exists(log_path):
            return []

        history = []
        with open(log_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    history.append(_safe_event(json.loads(line)))
        return history

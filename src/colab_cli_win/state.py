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

import contextlib
import hashlib
import tempfile
import json
import os
from datetime import datetime
from typing import Dict, Optional, Tuple, Iterator

import filelock
from pydantic import BaseModel, ConfigDict, Field


class SessionState(BaseModel):
    name: str
    token: str
    url: str
    endpoint: str
    token_expires_at: Optional[datetime] = None
    variant: str = "DEFAULT"
    accelerator: str = "NONE"
    machine_shape: str = "STANDARD"
    kernel_id: Optional[str] = None
    session_id: Optional[str] = None
    last_execution: Optional[Tuple[str, Optional[str], str]] = None
    running: Optional[str] = None


class UpdateNotice(BaseModel):
    model_config = ConfigDict(extra="ignore")

    affects: str
    message: str


class Settings(BaseModel):
    log_dir: Optional[str] = None
    update_url: str = "https://pypi.org/pypi/google-colab-cli/json"
    notices_url: str = (
        "https://raw.githubusercontent.com/googlecolab/google-colab-cli/"
        "refs/tags/notices/notices.json"
    )
    last_check: Optional[datetime] = None
    enable_update_check: bool = True
    latest_version: Optional[str] = None
    update_notices: list[UpdateNotice] = Field(default_factory=list)
    use_public_api: bool = False
    public_api_supported: Optional[bool] = None
    tunnel_api_supported: Optional[bool] = None


_OWNER_ONLY_MODE = 0o600


def private_opener(path: str, flags: int) -> int:
    """Opens `path` for `open(opener=...)` and returns its file descriptor.

    New files are created readable only by the owner.
    """
    return os.open(path, flags, _OWNER_ONLY_MODE)


def make_private(path: str) -> None:
    """Restricts an existing file to owner-only access, ignoring errors."""
    with contextlib.suppress(OSError):
        os.chmod(path, _OWNER_ONLY_MODE)


class _LockedFileStore:
    def __init__(self, path: str):
        self.path = path
        self.lock_path = "%s.lock" % self.path
        # ReadWriteLock gives us shared (concurrent) readers and exclusive
        # writers -- the cross-platform equivalent of fcntl LOCK_SH/LOCK_EX.
        # is_singleton=False keeps each store's lock independent: with the
        # default (True), two StateStore instances for the same path in one
        # process are merged into a single reentrant lock, whose reentrancy
        # guard then raises RuntimeError when two threads contend for the write
        # lock. We want them to actually serialize via the underlying file lock.
        self._rwlock = filelock.ReadWriteLock(self.lock_path, is_singleton=False)
        self._ensure_dir()
        make_private(self.path)

    def _ensure_dir(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)

    def _write_data(self, data: str):
        # The separate lock file remains valid across replacement. Close the
        # temporary handle first so Windows can rename it.
        temp = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=os.path.dirname(self.path), delete=False
        )
        try:
            with temp:
                temp.write(data)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp.name, self.path)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temp.name)

    def _read_data(self) -> str:
        try:
            with open(self.path, encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""


class SettingsStore(_LockedFileStore):
    def __init__(self, path: Optional[str] = None):
        if not path:
            path = os.path.expanduser("~/.config/colab-cli-win/settings.json")
        super().__init__(path)

    def load(self) -> Settings:
        with self._rwlock.read_lock():
            try:
                content = self._read_data()
                if not content or content.isspace():
                    return Settings()
                data = json.loads(content)
                return Settings.model_validate(data)
            except Exception:
                return Settings()

    def save(self, settings: Settings):
        with self._rwlock.write_lock():
            self._write_data(settings.model_dump_json(indent=2))


def get_log_directory() -> str:
    """Resolve diagnostic and history storage from the per-user CLI settings."""
    default = os.path.expanduser("~/.config/colab-cli-win")
    settings_path = os.path.join(default, "settings.json")
    if os.path.isfile(settings_path):
        configured = SettingsStore(settings_path).load().log_dir
        if configured:
            return os.path.expanduser(configured)
    return default


class StateStore(_LockedFileStore):
    def __init__(self, path: Optional[str] = None):
        if not path:
            path = os.path.expanduser("~/.config/colab-cli-win/sessions.json")
        super().__init__(path)

    def _load_raw(self, *, strict: bool = False) -> Dict[str, SessionState]:
        content = self._read_data()
        if not content.strip():
            return {}
        try:
            return {k: SessionState(**v) for k, v in json.loads(content).items()}
        except (ValueError, TypeError, AttributeError):
            if strict:
                raise
            return {}

    def _save_raw(self, sessions: Dict[str, SessionState]):
        self._write_data(
            json.dumps(
                {k: v.model_dump(mode="json") for k, v in sessions.items()}, indent=2
            )
        )

    @contextlib.contextmanager
    def reserve_name(self, name: str) -> Iterator[bool]:
        # Serialize creators of the same user-supplied name across processes.
        # Unrelated sessions can still be read, created or stopped.
        digest = hashlib.sha256(name.encode("utf-8")).hexdigest()
        lock = filelock.FileLock(f"{self.path}.{digest}.lock")
        try:
            reservation = lock.acquire(timeout=0)
        except filelock.Timeout:
            yield False
            return
        with reservation:
            with self._rwlock.read_lock():
                available = name not in self._load_raw(strict=True)
            yield available

    def add(self, state: SessionState):
        with self._rwlock.write_lock():
            sessions = self._load_raw(strict=True)
            sessions[state.name] = state
            self._save_raw(sessions)

    def update(self, state: SessionState, field: str, *fields: str) -> bool:
        """Merge changed fields only while the original endpoint owns the name."""
        with self._rwlock.write_lock():
            sessions = self._load_raw(strict=True)
            current = sessions.get(state.name)
            if current is None or current.endpoint != state.endpoint:
                return False
            for key in (field, *fields):
                setattr(current, key, getattr(state, key))
            self._save_raw(sessions)
            return True

    def get(self, name: str) -> Optional[SessionState]:
        with self._rwlock.read_lock():
            return self._load_raw().get(name)

    def remove(self, name: str, *, endpoint: Optional[str] = None) -> bool:
        with self._rwlock.write_lock():
            sessions = self._load_raw(strict=True)
            current = sessions.get(name)
            if current is not None and (
                endpoint is None or current.endpoint == endpoint
            ):
                del sessions[name]
                self._save_raw(sessions)
                return True
            return False

    def list(self) -> Dict[str, SessionState]:
        with self._rwlock.read_lock():
            return self._load_raw()

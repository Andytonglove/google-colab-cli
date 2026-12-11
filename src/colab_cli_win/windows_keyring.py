"""Store long OAuth credentials in Windows Credential Manager."""

from filelock import FileLock


class WindowsTokenStore:
    # WinCred stores at most 2560 UTF-16 bytes per generic credential.
    # 640 Unicode code points fit even when every character is a surrogate pair.
    CHARS = 640
    PREFIX = "colab-cli-win:parts:"

    def __init__(self, backend, service, user, lock_path):
        self.backend = backend
        self.service = service
        self.user = user
        self.lock = FileLock(lock_path, timeout=10)

    def _part(self, bank, index):
        return f"{self.service}/oauth/{bank}/{index}"

    def _manifest(self, value):
        if value and value.startswith(self.PREFIX):
            bank, count = value.removeprefix(self.PREFIX).split(":")
            if bank not in ("a", "b") or not count.isdecimal() or int(count) < 1:
                raise ValueError("Invalid Windows token manifest")
            return bank, int(count)
        return None, 0

    def _clear_bank(self, bank):
        # Parts are created in order and removed in reverse. This also
        # recovers an interrupted write without storing a separate index.
        count = 0
        while self.backend.get_password(self._part(bank, count), self.user) is not None:
            count += 1
        for index in reversed(range(count)):
            self.backend.delete_password(self._part(bank, index), self.user)

    def get(self):
        with self.lock:
            value = self.backend.get_password(self.service, self.user)
            bank, count = self._manifest(value)
            if bank is None:
                return value
            parts = []
            for index in range(count):
                part = self.backend.get_password(self._part(bank, index), self.user)
                if part is None:
                    raise ValueError("Incomplete Windows token in Credential Manager")
                parts.append(part)
            return "".join(parts)

    def set(self, value):
        with self.lock:
            old = self.backend.get_password(self.service, self.user)
            active, _ = self._manifest(old)
            bank = "b" if active == "a" else "a"
            self._clear_bank(bank)
            if len(value.encode("utf-16-le")) <= 2560:
                root = value
            else:
                parts = [
                    value[i : i + self.CHARS] for i in range(0, len(value), self.CHARS)
                ]
                for index, part in enumerate(parts):
                    self.backend.set_password(self._part(bank, index), self.user, part)
                root = f"{self.PREFIX}{bank}:{len(parts)}"
            # Publish last, keeping the previous token usable if any write fails.
            self.backend.set_password(self.service, self.user, root)
            if active is not None:
                self._clear_bank(active)

    def delete(self):
        with self.lock:
            # Delete the pointer first. An interrupted logout can be retried.
            try:
                self.backend.delete_password(self.service, self.user)
            finally:
                # Preserve all parts if deletion of the active pointer failed.
                if self.backend.get_password(self.service, self.user) is None:
                    for bank in ("a", "b"):
                        self._clear_bank(bank)

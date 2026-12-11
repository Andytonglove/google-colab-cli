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
        size_key = self._part(bank, "count")
        saved = self.backend.get_password(size_key, self.user)
        count = int(saved or 0)
        # Older interrupted writes may have a contiguous tail without a count.
        while self.backend.get_password(self._part(bank, count), self.user) is not None:
            count += 1
        for index in reversed(range(count)):
            key = self._part(bank, index)
            if self.backend.get_password(key, self.user) is not None:
                self.backend.delete_password(key, self.user)
        if saved is not None:
            self.backend.delete_password(size_key, self.user)

    def _remember_active_size(self, root):
        # Preserve the legacy manifest before replacing/deleting the pointer so
        # cleanup can be retried even if a middle part is already missing.
        try:
            bank, count = self._manifest(root)
        except ValueError:
            # A damaged pointer should still allow logout or a fresh login.
            return None
        if bank:
            key = self._part(bank, "count")
            if self.backend.get_password(key, self.user) is None:
                self.backend.set_password(key, self.user, str(count))
        return bank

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
            active = self._remember_active_size(old)
            bank = "b" if active == "a" else "a"
            self._clear_bank(bank)
            if len(value.encode("utf-16-le")) <= 2560:
                root = value
            else:
                parts = [
                    value[i : i + self.CHARS] for i in range(0, len(value), self.CHARS)
                ]
                self.backend.set_password(
                    self._part(bank, "count"), self.user, str(len(parts))
                )
                for index, part in enumerate(parts):
                    self.backend.set_password(self._part(bank, index), self.user, part)
                root = f"{self.PREFIX}{bank}:{len(parts)}"
            # Publish last, keeping the previous token usable if any write fails.
            self.backend.set_password(self.service, self.user, root)
            if active is not None:
                self._clear_bank(active)

    def delete(self):
        with self.lock:
            root = self.backend.get_password(self.service, self.user)
            self._remember_active_size(root)
            # Delete the pointer first. An interrupted logout can be retried.
            try:
                self.backend.delete_password(self.service, self.user)
            finally:
                # Preserve all parts if deletion of the active pointer failed.
                if self.backend.get_password(self.service, self.user) is None:
                    for bank in ("a", "b"):
                        self._clear_bank(bank)

"""An in-memory stand-in for services/storage.StorageService, injected through
the get_storage dependency (the fake_storage fixture)."""

from urllib.parse import quote

from autoledge.services.storage import StorageServiceError


class FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}  # path -> (data, type)
        self.deleted: list[str] = []
        self.failing: set[str] = set()  # "upload", "delete", "sign"

    def _maybe_fail(self, operation: str) -> None:
        if operation in self.failing:
            raise StorageServiceError(f"Storage {operation} failed with status 503")

    def upload(self, path: str, data: bytes, content_type: str) -> None:
        self._maybe_fail("upload")
        if path in self.objects:
            raise StorageServiceError("Storage upload failed with status 400")
        self.objects[path] = (data, content_type)

    def delete(self, path: str) -> None:
        self._maybe_fail("delete")
        self.objects.pop(path, None)
        self.deleted.append(path)

    def signed_url(
        self, path: str, *, expires_in: int = 60, download_name: str | None = None
    ) -> str:
        self._maybe_fail("sign")
        if path not in self.objects:
            raise StorageServiceError("Storage sign failed with status 400")
        url = f"https://storage.test/sign/{path}?token=fake-token&expires={expires_in}"
        if download_name is not None:
            url += f"&download={quote(download_name, safe='')}"
        return url

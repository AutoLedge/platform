"""Supabase Storage access. The only module that talks to Storage.

Calls the Storage REST API with httpx, authenticated with the backend-only
SUPABASE_SECRET_KEY (sent as `apikey` and as the Bearer token; Supabase accepts
the second only when it equals the first). The key bypasses Row Level
Security, so it never leaves the backend and is never sent anywhere else.

Every failure (a non-2xx answer or a network error) becomes StorageServiceError,
whose message never contains the key, a token, a URL or a response body;
routes turn it into 502 "File storage is unavailable".

Routes get the service through the `get_storage` dependency, so tests can
replace it with an in-memory fake (app.dependency_overrides).
"""

from urllib.parse import quote

import httpx
from pydantic import SecretStr

from autoledge.core.config import settings

INVOICE_BUCKET = "invoice-files"
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# No retries: a failed call is reported at once.
TIMEOUT = httpx.Timeout(10.0)
UPLOAD_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class StorageServiceError(Exception):
    """Storage failed or is unreachable. Message never contains keys, tokens or URLs."""


def _network_transport() -> httpx.BaseTransport:
    """The real network. Tests replace this so nothing reaches Storage by accident."""
    return httpx.HTTPTransport()


class StorageService:
    """Upload, delete and sign objects in one Storage bucket."""

    def __init__(
        self,
        supabase_url: str,
        secret_key: SecretStr,
        *,
        bucket: str = INVOICE_BUCKET,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = f"{supabase_url.rstrip('/')}/storage/v1"
        self._key = secret_key
        self.bucket = bucket
        self._transport = transport

    def __repr__(self) -> str:  # never the key
        return f"StorageService(bucket={self.bucket!r})"

    def upload(self, path: str, data: bytes, content_type: str) -> None:
        """Create the object at `path`. Fails if it already exists (no upsert)."""
        self._request(
            "upload",
            "POST",
            f"/object/{self.bucket}/{_quote_path(path)}",
            content=data,
            headers={"Content-Type": content_type, "x-upsert": "false"},
            timeout=UPLOAD_TIMEOUT,
        )

    def delete(self, path: str) -> None:
        """Delete the object at `path`. A missing object counts as deleted.

        Uses the bulk endpoint, which answers 200 with the objects it removed
        (an empty list when there was none); the single-object endpoint
        answers 400 for a missing object, like it does for real errors.
        """
        self._request(
            "delete",
            "DELETE",
            f"/object/{self.bucket}",
            json={"prefixes": [path]},
        )

    def signed_url(
        self, path: str, *, expires_in: int = 60, download_name: str | None = None
    ) -> str:
        """A full URL that serves the object for `expires_in` seconds.

        The URL carries a token: a credential. Return it to the caller only;
        never store or log it. With `download_name`, the browser saves the
        file under that name.
        """
        response = self._request(
            "sign",
            "POST",
            f"/object/sign/{self.bucket}/{_quote_path(path)}",
            json={"expiresIn": expires_in},
        )
        try:
            relative = response.json()["signedURL"]
        except ValueError, KeyError, TypeError:
            raise StorageServiceError("Storage sign answer had no signed URL") from None
        if not isinstance(relative, str) or not relative.startswith("/"):
            raise StorageServiceError("Storage sign answer had no signed URL")
        url = f"{self._base_url}{relative}"
        if download_name is not None:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}download={quote(download_name, safe='')}"
        return url

    def _request(
        self,
        operation: str,
        method: str,
        endpoint: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: httpx.Timeout = TIMEOUT,
        **kwargs,
    ) -> httpx.Response:
        key = self._key.get_secret_value()
        all_headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        if headers:
            all_headers.update(headers)
        transport = self._transport or _network_transport()
        try:
            with httpx.Client(
                base_url=self._base_url, transport=transport, timeout=timeout
            ) as client:
                response = client.request(
                    method, endpoint, headers=all_headers, **kwargs
                )
        except httpx.HTTPError as exc:
            # The class name only: httpx messages can include the URL.
            raise StorageServiceError(
                f"Storage {operation} failed: {type(exc).__name__}"
            ) from None
        if not response.is_success:
            raise StorageServiceError(
                f"Storage {operation} failed with status {response.status_code}"
            )
        return response


def _quote_path(path: str) -> str:
    return quote(path, safe="/")


def get_storage() -> StorageService:
    """FastAPI dependency: the invoice-files bucket, with the app's settings."""
    return StorageService(settings.SUPABASE_URL, settings.SUPABASE_SECRET_KEY)

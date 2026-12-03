"""services/storage.py: the Storage REST calls (on a mock transport) and one
round trip against the real local Storage."""

import json
import uuid

import httpx
import pytest
from pydantic import SecretStr

from autoledge.services.storage import (
    INVOICE_BUCKET,
    XLSX_CONTENT_TYPE,
    StorageService,
    StorageServiceError,
    get_storage,
)

KEY = "sb_secret_unit-test-key-0123456789"
BASE = "http://storage.test"
PATH = f"{uuid.uuid4()}/{uuid.uuid4()}/{uuid.uuid4()}"
TOKEN = "eyJ-signed-token-value"


def service_with(handler) -> tuple[StorageService, list[httpx.Request]]:
    """A service whose requests go to `handler`; returns it and the requests seen."""
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    service = StorageService(
        BASE, SecretStr(KEY), transport=httpx.MockTransport(record)
    )
    return service, seen


def assert_authenticated(request: httpx.Request) -> None:
    assert request.headers["apikey"] == KEY
    assert request.headers["authorization"] == f"Bearer {KEY}"


def assert_nothing_sensitive(error: Exception, *extra: str) -> None:
    text = f"{error} {error!r}"
    for secret in (KEY, BASE, "storage/v1", PATH, TOKEN, *extra):
        assert secret not in text
    # No chained httpx error (whose message can hold the URL) in a traceback.
    assert error.__cause__ is None
    assert error.__context__ is None or error.__suppress_context__


class TestUpload:
    def test_posts_the_bytes_to_the_object_path(self):
        service, seen = service_with(lambda r: httpx.Response(200, json={"Key": "x"}))
        service.upload(PATH, b"PK\x03\x04data", XLSX_CONTENT_TYPE)

        (request,) = seen
        assert request.method == "POST"
        assert str(request.url) == f"{BASE}/storage/v1/object/{INVOICE_BUCKET}/{PATH}"
        assert_authenticated(request)
        assert request.headers["content-type"] == XLSX_CONTENT_TYPE
        assert request.headers["x-upsert"] == "false"
        assert request.content == b"PK\x03\x04data"

    @pytest.mark.parametrize("status", [400, 401, 403, 409, 413, 500, 503])
    def test_non_2xx_is_a_storage_error(self, status):
        body = f"error body mentioning {KEY} and {PATH}"
        service, _ = service_with(lambda r: httpx.Response(status, text=body))
        with pytest.raises(StorageServiceError) as caught:
            service.upload(PATH, b"x", XLSX_CONTENT_TYPE)
        assert str(status) in str(caught.value)
        assert_nothing_sensitive(caught.value, "error body")

    @pytest.mark.parametrize(
        "exc", [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError]
    )
    def test_network_error_is_a_storage_error(self, exc):
        def fail(request):
            raise exc(f"failed calling {request.url} with {KEY}", request=request)

        service, _ = service_with(fail)
        with pytest.raises(StorageServiceError) as caught:
            service.upload(PATH, b"x", XLSX_CONTENT_TYPE)
        assert_nothing_sensitive(caught.value)


class TestDelete:
    def test_deletes_through_the_bulk_endpoint(self):
        service, seen = service_with(lambda r: httpx.Response(200, json=[{}]))
        service.delete(PATH)

        (request,) = seen
        assert request.method == "DELETE"
        assert str(request.url) == f"{BASE}/storage/v1/object/{INVOICE_BUCKET}"
        assert_authenticated(request)
        assert json.loads(request.content) == {"prefixes": [PATH]}

    def test_a_missing_object_counts_as_deleted(self):
        service, _ = service_with(lambda r: httpx.Response(200, json=[]))
        service.delete(PATH)  # no error

    def test_failure_is_a_storage_error(self):
        service, _ = service_with(lambda r: httpx.Response(500, text=KEY))
        with pytest.raises(StorageServiceError) as caught:
            service.delete(PATH)
        assert_nothing_sensitive(caught.value)


class TestSignedUrl:
    def signed(self, request):
        return httpx.Response(
            200,
            json={"signedURL": f"/object/sign/{INVOICE_BUCKET}/{PATH}?token={TOKEN}"},
        )

    def test_returns_the_full_url(self):
        service, seen = service_with(self.signed)
        url = service.signed_url(PATH)

        (request,) = seen
        assert request.method == "POST"
        assert (
            str(request.url) == f"{BASE}/storage/v1/object/sign/{INVOICE_BUCKET}/{PATH}"
        )
        assert_authenticated(request)
        assert json.loads(request.content) == {"expiresIn": 60}
        assert url == (
            f"{BASE}/storage/v1/object/sign/{INVOICE_BUCKET}/{PATH}?token={TOKEN}"
        )

    def test_expiry_and_download_name(self):
        service, seen = service_with(self.signed)
        url = service.signed_url(
            PATH, expires_in=30, download_name="My invoice (1)&x=é.xlsx"
        )
        assert json.loads(seen[0].content) == {"expiresIn": 30}
        assert url.endswith(
            f"?token={TOKEN}&download=My%20invoice%20%281%29%26x%3D%C3%A9.xlsx"
        )

    @pytest.mark.parametrize(
        "response",
        [
            httpx.Response(200, json={}),
            httpx.Response(200, json={"signedURL": None}),
            httpx.Response(200, text="not json"),
            httpx.Response(400, json={"error": "not_found"}),
        ],
    )
    def test_bad_answer_is_a_storage_error(self, response):
        service, _ = service_with(lambda r: response)
        with pytest.raises(StorageServiceError) as caught:
            service.signed_url(PATH)
        assert_nothing_sensitive(caught.value)


def test_repr_never_shows_the_key():
    service = StorageService(BASE, SecretStr(KEY))
    assert KEY not in repr(service) and KEY not in str(service)


def test_get_storage_uses_the_settings():
    from autoledge.core.config import settings

    service = get_storage()
    assert isinstance(service, StorageService)
    assert service.bucket == INVOICE_BUCKET
    assert service._base_url == f"{settings.SUPABASE_URL}/storage/v1"
    assert settings.SUPABASE_SECRET_KEY.get_secret_value() not in repr(settings)


def test_tests_cannot_reach_real_storage():
    """The autouse guard: without a Storage fixture, the network is refused."""
    with pytest.raises(AssertionError, match="must not call Storage"):
        get_storage().delete(PATH)


class TestLocalStorage:
    """Against the real Storage of the local stack (supabase start)."""

    def test_upload_sign_fetch_delete(self, local_storage):
        path = f"{uuid.uuid4()}/{uuid.uuid4()}/{uuid.uuid4()}"
        data = b"PK\x03\x04" + uuid.uuid4().bytes * 64
        local_storage.upload(path, data, XLSX_CONTENT_TYPE)

        url = local_storage.signed_url(path, download_name="Invoice 147.xlsx")
        fetched = httpx.get(url, timeout=10)
        assert fetched.status_code == 200
        assert fetched.content == data
        assert "Invoice" in fetched.headers.get("content-disposition", "")

        local_storage.delete(path)
        assert httpx.get(url, timeout=10).status_code >= 400
        local_storage.delete(path)  # deleting again is fine

    def test_upload_does_not_overwrite(self, local_storage):
        path = f"{uuid.uuid4()}/{uuid.uuid4()}/{uuid.uuid4()}"
        local_storage.upload(path, b"PK\x03\x04first", XLSX_CONTENT_TYPE)
        with pytest.raises(StorageServiceError):
            local_storage.upload(path, b"PK\x03\x04second", XLSX_CONTENT_TYPE)

    def test_a_wrong_key_is_refused(self, local_storage):
        from autoledge.core.config import settings

        wrong = StorageService(settings.SUPABASE_URL, SecretStr("sb_secret_wrong"))
        with pytest.raises(StorageServiceError) as caught:
            wrong.upload(str(uuid.uuid4()), b"PK\x03\x04", XLSX_CONTENT_TYPE)
        assert "sb_secret_wrong" not in str(caught.value)

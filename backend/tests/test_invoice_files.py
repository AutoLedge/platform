"""POST, GET and DELETE /businesses/{id}/invoices/{invoice_id}/file.

Route tests use the in-memory fake storage; one flow runs against the real
local Storage.
"""

import logging
import uuid

import httpx
import pytest
from sqlalchemy import func, select

from autoledge.api.routes.invoices import display_name
from autoledge.models import Invoice, InvoiceFile
from autoledge.services.storage import StorageServiceError
from tests.factories import (
    add_member,
    make_business,
    make_counterparty,
    make_invoice,
    make_user,
)
from tests.workbooks import XLSX, rezip, template_bytes

MB5 = 5 * 1024 * 1024


@pytest.fixture
def owner(db_session):
    return make_user(db_session)


@pytest.fixture
def business(db_session, owner):
    return make_business(db_session, owner)


@pytest.fixture
def auth(owner, headers_for):
    return headers_for(owner)


@pytest.fixture
def invoice(db_session, business):
    return make_invoice(db_session, business, make_counterparty(db_session, business))


@pytest.fixture
def url(business, invoice):
    return f"/businesses/{business.id}/invoices/{invoice.id}/file"


def upload(client, url, headers, data=None, name="March invoice.xlsx", type=XLSX):
    data = template_bytes() if data is None else data
    return client.post(url, files={"file": (name, data, type)}, headers=headers)


def stored(db_session) -> list[InvoiceFile]:
    db_session.expire_all()
    return list(db_session.scalars(select(InvoiceFile)))


# --- upload and download -----------------------------------------------------


def test_upload_then_download(client, db_session, owner, url, auth, fake_storage):
    data = template_bytes()
    response = upload(client, url, auth, data)
    assert response.status_code == 201
    info = response.json()
    assert info["filename"] == "March invoice.xlsx"
    assert (info["content_type"], info["size_bytes"]) == (XLSX, len(data))
    assert set(info) == {"id", "filename", "content_type", "size_bytes", "uploaded_at"}

    [row] = stored(db_session)
    assert row.id == uuid.UUID(info["id"])
    assert row.uploaded_by == owner.id
    assert len(row.sha256) == 64

    response = client.get(url, headers=auth)
    assert response.status_code == 200
    download = response.json()
    assert set(download) == {"url", "filename", "expires_in"}
    assert download["url"].startswith("https://storage.test/")
    assert (download["filename"], download["expires_in"]) == ("March invoice.xlsx", 60)
    assert "download=March%20invoice.xlsx" in download["url"]
    assert "storage_path" not in response.text


def test_the_path_is_ids_only(
    client, db_session, business, invoice, url, auth, fake_storage
):
    upload(client, url, auth, name="secret-client-name.xlsx")
    [row] = stored(db_session)
    path = f"{business.id}/{invoice.id}/{row.id}"
    assert row.storage_path == path
    assert list(fake_storage.objects) == [path]
    assert "secret" not in path


def test_the_content_type_is_checked_by_content(
    client, db_session, url, auth, fake_storage
):
    # A valid workbook sent as a PDF is accepted and stored as xlsx...
    assert upload(client, url, auth, type="application/pdf").status_code == 201
    [(_, content_type)] = fake_storage.objects.values()
    assert content_type == stored(db_session)[0].content_type == XLSX
    # ...and PDF bytes named .xlsx are refused.
    pdf = upload(client, url, auth, b"%PDF-1.7\n" + bytes(512), type=XLSX)
    assert pdf.status_code == 422


@pytest.mark.parametrize(
    ("sent", "shown"),
    [
        ("invoice.xlsx", "invoice.xlsx"),
        ("C:\\Users\\me\\Desktop\\inv.xlsx", "inv.xlsx"),
        ("../../etc/passwd", "passwd"),
        ("a\x00b\nc\x7f.xlsx", "abc.xlsx"),
        ("  spaced.xlsx  ", "spaced.xlsx"),
        ("folder/", "invoice.xlsx"),
        ("\x01\x02", "invoice.xlsx"),
        ("", "invoice.xlsx"),
        (None, "invoice.xlsx"),
        ("x" * 300, "x" * 255),
    ],
)
def test_display_name(sent, shown):
    assert display_name(sent) == shown


def test_replacing_removes_the_old_row_and_object(
    client, db_session, url, auth, fake_storage
):
    upload(client, url, auth, name="first.xlsx")
    [old] = stored(db_session)
    old_id, old_path = old.id, old.storage_path

    assert upload(client, url, auth, name="second.xlsx").status_code == 201
    [new] = stored(db_session)
    assert new.id != old_id and new.original_filename == "second.xlsx"
    assert list(fake_storage.objects) == [new.storage_path]
    assert fake_storage.deleted == [old_path]


def test_a_failing_database_step_deletes_the_new_object(
    client, db_session, url, auth, fake_storage, monkeypatch
):
    def fail():
        raise RuntimeError("database down")

    monkeypatch.setattr(db_session, "commit", fail)
    with pytest.raises(RuntimeError):
        upload(client, url, auth)
    assert fake_storage.objects == {}
    assert len(fake_storage.deleted) == 1


# --- refusals ----------------------------------------------------------------

REFUSED = {
    "not a zip": lambda: b"not a workbook" * 100,
    "macros": lambda: rezip(template_bytes(), add={"xl/vbaProject.bin": bytes(64)}),
    "external links": lambda: rezip(
        template_bytes(), add={"xl/externalLinks/externalLink1.xml": b"<a/>"}
    ),
    "zip bomb": lambda: rezip(
        template_bytes(), add={"xl/media/padding.bin": bytes(30 * 2**20)}
    ),
}


@pytest.mark.parametrize("case", REFUSED)
def test_a_refused_workbook_is_422(client, db_session, url, auth, fake_storage, case):
    assert upload(client, url, auth, REFUSED[case]()).status_code == 422
    assert fake_storage.objects == {} and stored(db_session) == []


def test_over_5_mb_is_413(client, url, auth, fake_storage):
    assert upload(client, url, auth, bytes(MB5 + 1)).status_code == 413
    assert fake_storage.objects == {}


# --- access ------------------------------------------------------------------


def send(client, method, url, headers=None):
    if method == "post":
        return upload(client, url, headers or {})
    return getattr(client, method)(url, headers=headers or {})


@pytest.fixture
def with_file(client, url, auth, fake_storage):
    assert upload(client, url, auth).status_code == 201


@pytest.mark.parametrize("method", ["post", "get", "delete"])
def test_access(client, db_session, business, url, headers_for, with_file, method):
    assert send(client, method, url).status_code == 401
    stranger = make_user(db_session)
    make_business(db_session, stranger)
    assert send(client, method, url, headers_for(stranger)).status_code == 404
    member = make_user(db_session)
    add_member(db_session, business, member)
    assert send(client, method, url, headers_for(member)).status_code < 300


@pytest.mark.parametrize("method", ["post", "get", "delete"])
def test_another_business_invoice_or_an_unknown_id_is_404(
    client, db_session, business, auth, fake_storage, method
):
    theirs = make_business(db_session, make_user(db_session))
    their_invoice = make_invoice(
        db_session, theirs, make_counterparty(db_session, theirs)
    )
    for invoice_id in (their_invoice.id, uuid.uuid4()):
        target = f"/businesses/{business.id}/invoices/{invoice_id}/file"
        response = send(client, method, target, auth)
        assert (response.status_code, response.json()["detail"]) == (
            404,
            "Invoice not found",
        )
    assert fake_storage.objects == {}


@pytest.mark.parametrize("method", ["get", "delete"])
def test_no_file_is_404(client, url, auth, fake_storage, method):
    response = getattr(client, method)(url, headers=auth)
    assert (response.status_code, response.json()["detail"]) == (
        404,
        "This invoice has no file",
    )


# --- delete ------------------------------------------------------------------


def test_delete(client, db_session, invoice, url, auth, fake_storage, with_file):
    [row] = stored(db_session)
    path = row.storage_path

    assert client.delete(url, headers=auth).status_code == 204
    assert stored(db_session) == []
    assert fake_storage.objects == {} and fake_storage.deleted == [path]
    assert db_session.get(Invoice, invoice.id) is not None
    assert client.get(url, headers=auth).status_code == 404


def test_a_storage_failure_on_file_delete_is_logged_not_fatal(
    client, db_session, invoice, url, auth, fake_storage, with_file, caplog
):
    [row] = stored(db_session)
    file_id, path = row.id, row.storage_path
    fake_storage.failing = {"delete"}

    with caplog.at_level(logging.WARNING):
        assert client.delete(url, headers=auth).status_code == 204
    assert stored(db_session) == []
    assert f"invoice {invoice.id}, file {file_id}" in caplog.text
    assert path not in caplog.text and "March" not in caplog.text


# --- Storage down ------------------------------------------------------------


def test_storage_down_on_upload_is_502(client, db_session, url, auth, fake_storage):
    fake_storage.failing = {"upload"}
    response = upload(client, url, auth)
    assert response.json() == {"detail": "File storage is unavailable"}
    assert response.status_code == 502
    assert db_session.scalar(select(func.count()).select_from(InvoiceFile)) == 0


def test_storage_down_on_download_is_502(client, url, auth, fake_storage, with_file):
    fake_storage.failing = {"sign"}
    response = client.get(url, headers=auth)
    assert response.json() == {"detail": "File storage is unavailable"}
    assert response.status_code == 502


# --- the real local Storage --------------------------------------------------


def test_end_to_end_with_local_storage(client, db_session, url, auth, local_storage):
    from autoledge.main import app
    from autoledge.services.storage import get_storage

    data = template_bytes()
    app.dependency_overrides[get_storage] = lambda: local_storage
    try:
        assert upload(client, url, auth, data).status_code == 201
        [row] = stored(db_session)
        path = row.storage_path

        signed = client.get(url, headers=auth).json()["url"]
        fetched = httpx.get(signed, timeout=30)
        assert fetched.status_code == 200 and fetched.content == data

        assert client.delete(url, headers=auth).status_code == 204
        with pytest.raises(StorageServiceError):
            local_storage.signed_url(path)
    finally:
        app.dependency_overrides.pop(get_storage, None)

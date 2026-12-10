"""Auth dependencies (N9): 401 / 503 / 404 / 403 / 200, on a small app that uses
the real dependencies and router factories."""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from autoledge.api import deps, routers
from autoledge.db.session import get_db
from tests.factories import add_member, make_business, make_user


@pytest.fixture
def auth_client(db_session, fake_jwks):
    app = FastAPI()
    me = routers.user_router()
    biz = routers.business_router()

    @me.get("/n9/me")
    def who(user: deps.CurrentUser):
        return {"id": str(user.id)}

    @biz.get("/n9")
    def member_route(ctx: deps.CurrentBusiness):
        return {"role": ctx.role.value}

    @biz.post("/n9/owner-only")
    def owner_route(ctx: deps.OwnerBusiness):
        return {"ok": True}

    app.include_router(me)
    app.include_router(biz)
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


BAD_TOKENS = {
    "expired": {"exp_in": -60},  # beyond the API's 30 s clock-skew leeway
    "wrong audience": {"aud": "anon"},
    "wrong issuer": {"iss": "https://evil.example/auth/v1"},
    "HS256 instead of ES256": {"alg": "HS256"},
    "anonymous session": {"is_anonymous": True},
}


def test_no_token_is_401_with_www_authenticate(auth_client):
    response = auth_client.get("/n9/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_garbage_token_is_401(auth_client):
    response = auth_client.get("/n9/me", headers={"Authorization": "Bearer abc"})
    assert response.status_code == 401


@pytest.mark.parametrize("claims", BAD_TOKENS.values(), ids=BAD_TOKENS.keys())
def test_bad_tokens_are_401(auth_client, db_session, headers_for, claims):
    user = make_user(db_session)
    response = auth_client.get("/n9/me", headers=headers_for(user, **claims))
    assert response.status_code == 401


def test_token_for_unknown_user_is_401(auth_client, headers_for):
    response = auth_client.get("/n9/me", headers=headers_for(uuid.uuid4()))
    assert response.status_code == 401


def test_valid_token_returns_the_users_id(auth_client, db_session, headers_for):
    user = make_user(db_session)
    response = auth_client.get("/n9/me", headers=headers_for(user))
    assert response.status_code == 200
    assert response.json() == {"id": str(user.id)}


def test_key_endpoint_down_is_503_not_401(
    auth_client, db_session, headers_for, fake_jwks
):
    user = make_user(db_session)
    fake_jwks.down = True  # a 401 here would sign every user out
    response = auth_client.get("/n9/me", headers=headers_for(user))
    assert response.status_code == 503


def test_non_member_and_unknown_business_are_404(auth_client, db_session, headers_for):
    user, other = make_user(db_session), make_user(db_session)
    business = make_business(db_session, other)
    headers = headers_for(user)
    assert (
        auth_client.get(f"/businesses/{business.id}/n9", headers=headers).status_code
        == 404
    )
    assert (
        auth_client.get(f"/businesses/{uuid.uuid4()}/n9", headers=headers).status_code
        == 404
    )


def test_business_route_without_token_is_401(auth_client, db_session):
    business = make_business(db_session, make_user(db_session))
    assert auth_client.get(f"/businesses/{business.id}/n9").status_code == 401


def test_member_is_200_but_403_on_owner_only(auth_client, db_session, headers_for):
    owner, member = make_user(db_session), make_user(db_session)
    business = make_business(db_session, owner)
    add_member(db_session, business, member)
    headers = headers_for(member)
    response = auth_client.get(f"/businesses/{business.id}/n9", headers=headers)
    assert (response.status_code, response.json()["role"]) == (200, "member")
    response = auth_client.post(
        f"/businesses/{business.id}/n9/owner-only", headers=headers
    )
    assert response.status_code == 403


def test_owner_passes_owner_only(auth_client, db_session, headers_for):
    owner = make_user(db_session)
    business = make_business(db_session, owner)
    response = auth_client.post(
        f"/businesses/{business.id}/n9/owner-only", headers=headers_for(owner)
    )
    assert response.status_code == 200


# --- every route of the real app ----------------------------------------------

PUBLIC = {"/", "/health", "/health/db"}
OWNER_ONLY = {
    ("PATCH", "/businesses/{business_id}"),
    ("POST", "/businesses/{business_id}/plaid/link-token"),
    ("POST", "/businesses/{business_id}/plaid/items"),
    ("DELETE", "/businesses/{business_id}/plaid/items/{item_id}"),
}


def _operations():
    from autoledge.main import app

    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            yield method.upper(), path


@pytest.mark.parametrize(("method", "path"), sorted(_operations()))
def test_every_route_is_protected(client, db_session, headers_for, method, path):
    """No token: 401. A business route: 404 for a stranger, and open to any
    member except on the owner-only routes (403). Other ids in the path are
    random, so a member may still get the route's own 404."""
    if path in PUBLIC:
        return
    owner, member, stranger = (make_user(db_session) for _ in range(3))
    business = make_business(db_session, owner)
    add_member(db_session, business, member)
    make_business(db_session, stranger)
    url = path.replace("{business_id}", str(business.id))
    while "{" in url:
        start, end = url.index("{"), url.index("}")
        url = url[:start] + str(uuid.uuid4()) + url[end + 1 :]

    assert client.request(method, url).status_code == 401
    if not path.startswith("/businesses/{business_id}"):
        return
    response = client.request(method, url, headers=headers_for(stranger))
    assert (response.status_code, response.json()) == (
        404,
        {"detail": "Business not found"},
    )
    response = client.request(method, url, headers=headers_for(member))
    if (method, path) in OWNER_ONLY:
        assert response.status_code == 403
    else:
        assert response.status_code not in (401, 403)
        assert response.json() != {"detail": "Business not found"}

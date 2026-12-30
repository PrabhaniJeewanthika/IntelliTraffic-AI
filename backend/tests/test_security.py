from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, update

from app.core import crypto, security
from app.core.config import Settings, get_settings
from app.core.database import utcnow
from app.core.errors import TooManyRequests
from app.core.ratelimit import RateLimiter
from app.main import app
from app.models import AuditLog, Evidence, User
from app.services import audit, evidence
from tests.conftest import PASSWORD, Api


def login(client, password=PASSWORD, email="owner@demo.example"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_unknown_email_and_wrong_password_look_the_same():
    client = TestClient(app)
    wrong = login(client, "wrong-password")
    unknown = login(client, email="nobody@demo.example")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_account_locks_after_repeated_failures(db):
    client = TestClient(app)
    for _ in range(get_settings().max_failed_logins):
        login(client, "wrong-password")
    assert login(client).status_code == 401  # even the right password
    db.execute(update(User).values(locked_until=utcnow() - timedelta(minutes=1)))
    db.commit()
    assert login(client).status_code == 200


def test_refresh_rotates_and_reuse_ends_the_session():
    client = TestClient(app)
    login(client)
    first = client.cookies["refresh_token"]
    assert client.post("/api/auth/refresh").status_code == 200
    second = client.cookies["refresh_token"]
    assert first != second

    thief = TestClient(app, cookies={"refresh_token": first})
    assert thief.post("/api/auth/refresh").status_code == 401
    # The theft is noticed, so the newest token stops working too.
    assert client.post("/api/auth/refresh").status_code == 401


def test_refresh_cookie_is_hidden_from_scripts():
    cookie = login(TestClient(app)).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/api/auth" in cookie


def test_logout_ends_the_session():
    client = TestClient(app)
    login(client)
    token = client.cookies["refresh_token"]
    assert client.post("/api/auth/logout").status_code == 204
    again = TestClient(app, cookies={"refresh_token": token})
    assert again.post("/api/auth/refresh").status_code == 401


@pytest.mark.parametrize(
    ("claims", "key", "algorithm"),
    [
        ({}, "x" * 48, "HS256"),  # signed with another key
        ({}, None, "none"),  # not signed
        ({"exp": 1}, "j" * 48, "HS256"),  # expired
        ({"typ": "refresh"}, "j" * 48, "HS256"),
        ({"iss": "someone-else"}, "j" * 48, "HS256"),
    ],
)
def test_forged_tokens_are_refused(claims, key, algorithm):
    now = utcnow()
    body = {
        "sub": "1",
        "iss": "intellitraffic",
        "iat": now,
        "exp": now + timedelta(hours=1),
        "typ": "access",
    }
    token = jwt.encode({**body, **claims}, key, algorithm=algorithm)
    assert security.read_access_token(token) is None


def test_disabled_user_loses_access_at_once(admin, owner):
    users = admin.get("/users", params={"q": "owner@demo"})["items"]
    admin.patch(f"/users/{users[0]['id']}", {"is_active": False})
    owner.get("/auth/me", status=401)


def test_nobody_can_register_as_staff(anonymous):
    body = {"email": "a@demo.example", "full_name": "Someone", "password": PASSWORD}
    anonymous.post("/auth/register", {**body, "role": "ADMIN"}, status=422)
    anonymous.post("/auth/register", body, status=201)
    with TestClient(app) as client:
        assert login(client, email="a@demo.example").json()["user"]["role"] == "OWNER"


PUBLIC = {
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/refresh"),
    ("POST", "/api/auth/logout"),
    ("POST", "/api/payments/webhook"),
    ("GET", "/api/health"),
}


def all_endpoints():
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if (method.upper(), path) not in PUBLIC:
                yield method.upper(), path


@pytest.mark.parametrize(("method", "path"), list(all_endpoints()))
def test_every_other_endpoint_needs_a_login(method, path):
    url = path
    for name in ("user", "type", "rule", "claim", "zone", "camera", "job", "violation"):
        url = url.replace(f"{{{name}_id}}", "1")
    for name in ("evidence", "fine", "payment", "appeal"):
        url = url.replace(f"{{{name}_id}}", "1")
    reply = TestClient(app).request(method, url, json={})
    # Body checks may answer first, but never with data.
    assert reply.status_code in (401, 422)
    if reply.status_code == 422:
        assert method != "GET"


@pytest.mark.parametrize(
    "path", ["/users", "/audit-logs", "/reports/summary", "/cameras", "/ai/jobs", "/fine-rules"]
)
def test_owners_cannot_open_staff_pages(owner, path):
    owner.get(path, status=403)


def test_officers_cannot_administer(officer):
    officer.get("/users", status=403)
    officer.patch("/fine-rules/1", {"amount": "1.00"}, status=403)


def test_admins_cannot_issue_fines(admin, detect):
    admin.post(f"/violations/{detect()}/review", {"decision": "APPROVE"}, status=403)


def test_security_headers():
    headers = TestClient(app).get("/api/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in headers["content-security-policy"]


def test_other_origins_get_no_cors_access():
    reply = TestClient(app).get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in reply.headers


def test_unexpected_host_is_refused():
    assert TestClient(app).get("/api/health", headers={"Host": "evil.example"}).status_code == 400


def test_large_bodies_are_stopped(anonymous):
    anonymous.post("/auth/login", {"email": "x" * 2_000_000, "password": "x"}, status=413)


def test_validation_errors_do_not_repeat_the_password(anonymous):
    body = {"email": "bad", "full_name": "Someone", "password": "my-secret"}
    reply = anonymous.post("/auth/register", body, status=422)
    assert "my-secret" not in str(reply)


def test_encrypted_files_cannot_be_changed_or_swapped():
    blob = crypto.encrypt(b"picture", "a")
    assert crypto.decrypt(blob, "a") == b"picture"
    for broken, name in ((blob, "b"), (blob[:-1] + bytes([blob[-1] ^ 1]), "a"), (b"", "a")):
        with pytest.raises(crypto.DecryptionFailed):
            crypto.decrypt(broken, name)


def test_evidence_on_disk_is_unreadable_and_tampering_is_noticed(db, detect, officer):
    violation = officer.get(f"/violations/{detect()}")
    item = db.get(Evidence, violation["evidence"][0]["id"])
    path = evidence._path(item.storage_name)
    assert b"full frame" not in path.read_bytes()
    assert officer.get(f"/evidence/{item.id}/file") == b"full frame"
    path.write_bytes(path.read_bytes()[:-1] + b"\0")
    officer.get(f"/evidence/{item.id}/file", status=500)


def test_audit_chain_detects_changes(db, admin, fine_id):
    assert admin.get("/audit-logs/verify")["intact"] is True
    row = db.scalars(select(AuditLog).where(AuditLog.action == "fine.issued")).one()
    db.execute(update(AuditLog).where(AuditLog.sequence == row.sequence).values(details="{}"))
    db.commit()
    reply = admin.get("/audit-logs/verify")
    assert (reply["intact"], reply["first_broken"]) == (False, row.sequence)


def test_audit_chain_detects_a_deleted_last_entry(db, fine_id):
    last = db.scalars(select(AuditLog).order_by(AuditLog.sequence.desc()).limit(1)).one()
    db.delete(last)
    db.commit()
    assert audit.verify_chain(db)[0] is False


def test_rate_limiter():
    limiter = RateLimiter(limit=2, window_seconds=60)
    limiter.hit("a")
    limiter.hit("a")
    limiter.hit("b")
    with pytest.raises(TooManyRequests):
        limiter.hit("a")


@pytest.mark.parametrize(
    "bad",
    [
        {"jwt_secret": "short"},
        {"evidence_key": "bm90LTMyLWJ5dGVz"},
        {"environment": "production"},  # still on SQLite
        {
            "environment": "production",
            "database_url": "mysql+pymysql://u:p@db/x",
            "cors_origins": ["*"],
        },
    ],
)
def test_unsafe_settings_are_refused(bad):
    good = get_settings().model_dump() | {"database_url": "sqlite:///x.db"}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(good | bad))


def test_changing_the_password_ends_other_sessions():
    api = Api("owner")
    new = "a-brand-new-password"
    api.post("/auth/password", {"current_password": "wrong", "new_password": new}, status=409)
    api.post("/auth/password", {"current_password": PASSWORD, "new_password": new})
    assert api.client.post("/api/auth/refresh").status_code == 401
    assert login(TestClient(app), new).status_code == 200

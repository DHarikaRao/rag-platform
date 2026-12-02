import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
PASSWORD = "correct-horse-battery"


def new_email():
    return f"user-{uuid.uuid4().hex[:10]}@testmail.dev"


def register(email):
    return client.post("/auth/register", json={"email": email, "password": PASSWORD})


def login(email, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_register_login_and_me():
    email = new_email()
    assert register(email).status_code == 201
    r = login(email)
    assert r.status_code == 200
    token = r.json()["access_token"]
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["email"] == email


def test_duplicate_email_is_rejected():
    email = new_email()
    assert register(email).status_code == 201
    assert register(email).status_code == 409


def test_wrong_password_is_rejected():
    email = new_email()
    register(email)
    assert login(email, "not-the-password").status_code == 401


def test_unknown_email_gets_same_error_as_wrong_password():
    email = new_email()
    register(email)
    wrong_password = login(email, "not-the-password")
    unknown_user = login(new_email())
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json()


def test_me_requires_a_valid_token():
    assert client.get("/auth/me").status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.get("/auth/me", headers=bad).status_code == 401


def test_short_password_is_rejected():
    r = client.post("/auth/register", json={"email": new_email(), "password": "short"})
    assert r.status_code == 422

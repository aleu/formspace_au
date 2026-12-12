import csv

import pytest
from fastapi.testclient import TestClient

from app import main
from app.security import hash_password


@pytest.fixture
def client(tmp_path, monkeypatch):
    users_file = tmp_path / ".users"
    groups_dir = tmp_path / "groups"
    model_files_dir = tmp_path / "models"
    monkeypatch.setattr(main, "USERS_FILE", users_file)
    monkeypatch.setattr(main, "GROUPS_DIR", groups_dir)
    monkeypatch.setattr(main, "MODEL_FILES_DIR", model_files_dir)
    with users_file.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerow(["alice", "design-team", hash_password("correct horse")])
    return TestClient(main.app)


def test_login_lists_only_group_models_and_serves_glb(client):
    groups_dir = main.GROUPS_DIR
    model_files_dir = main.MODEL_FILES_DIR
    model_files_dir.mkdir()
    (model_files_dir / "sample.glb").write_bytes(b"demo-glb-data")
    (model_files_dir / "chair.glb").write_bytes(b"glb-data")
    (model_files_dir / "secret.glb").write_bytes(b"secret")
    (groups_dir / "demo").mkdir(parents=True)
    (groups_dir / "demo" / "sample.glb").symlink_to(model_files_dir / "sample.glb")
    (groups_dir / "design-team").mkdir(parents=True)
    (groups_dir / "design-team" / "chair.glb").symlink_to(model_files_dir / "chair.glb")
    (groups_dir / "design-team" / "notes.txt").write_text("private", encoding="utf-8")
    (groups_dir / "other-team").mkdir()
    (groups_dir / "other-team" / "secret.glb").symlink_to(model_files_dir / "secret.glb")

    assert client.get("/api/models").json() == [{"name": "sample.glb"}]
    demo_response = client.get("/api/models/sample.glb")
    assert demo_response.status_code == 200
    assert demo_response.content == b"demo-glb-data"

    login_response = client.post(
        "/api/auth/login", json={"username": "alice", "password": "correct horse"}
    )
    assert login_response.status_code == 200
    assert login_response.json() == {"username": "alice", "usergroup": "design-team"}
    assert client.get("/api/models").json() == [{"name": "chair.glb"}]

    model_response = client.get("/api/models/chair.glb")
    assert model_response.status_code == 200
    assert model_response.content == b"glb-data"
    assert client.get("/api/models/secret.glb").status_code == 404


def test_demo_models_are_available_without_users_file(client):
    groups_dir = main.GROUPS_DIR
    model_files_dir = main.MODEL_FILES_DIR
    model_files_dir.mkdir()
    (model_files_dir / "sample.glb").write_bytes(b"demo-glb-data")
    (groups_dir / "demo").mkdir(parents=True)
    (groups_dir / "demo" / "sample.glb").symlink_to(model_files_dir / "sample.glb")
    main.USERS_FILE.unlink()

    assert client.get("/api/models").json() == [{"name": "sample.glb"}]
    assert client.get("/api/models/sample.glb").content == b"demo-glb-data"


def test_group_cannot_reference_models_outside_model_files_dir(client, tmp_path):
    outside_model = tmp_path / "private.glb"
    outside_model.write_bytes(b"private-data")
    group_dir = main.GROUPS_DIR / "demo"
    group_dir.mkdir(parents=True)
    (group_dir / "private.glb").symlink_to(outside_model)

    assert client.get("/api/models").json() == []
    assert client.get("/api/models/private.glb").status_code == 404


def test_login_rejects_bad_password_and_traversal(client):
    response = client.post(
        "/api/auth/login", json={"username": "alice", "password": "incorrect"}
    )
    assert response.status_code == 401
    assert client.post(
        "/api/auth/login", json={"username": "alice", "password": "correct horse"}
    ).status_code == 200
    assert client.get("/api/models/%2e%2e%2f.users").status_code == 404


def test_signup_sets_password_for_provisioned_user_and_signs_in(client):
    with main.USERS_FILE.open("a", encoding="utf-8", newline="") as file:
        csv.writer(file).writerow(["bob", "research"])

    response = client.post(
        "/api/auth/signup",
        json={
            "username": "bob",
            "password": "new passphrase",
            "confirm_password": "new passphrase",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"username": "bob", "usergroup": "research"}
    assert client.get("/api/auth/me").json() == response.json()
    users = main.read_users()
    assert users["bob"][0] == "research"
    assert main.verify_password("new passphrase", users["bob"][1])


def test_signup_rejects_unprovisioned_user_and_existing_password(client):
    unprovisioned = client.post(
        "/api/auth/signup",
        json={
            "username": "unknown",
            "password": "new passphrase",
            "confirm_password": "different passphrase",
        },
    )
    assert unprovisioned.status_code == 401

    conflict = client.post(
        "/api/auth/signup",
        json={
            "username": "alice",
            "password": "new passphrase",
            "confirm_password": "different passphrase",
        },
    )
    assert conflict.status_code == 409


def test_signup_rejects_password_confirmation_mismatch(client):
    with main.USERS_FILE.open("a", encoding="utf-8", newline="") as file:
        csv.writer(file).writerow(["bob", "research"])

    response = client.post(
        "/api/auth/signup",
        json={
            "username": "bob",
            "password": "new passphrase",
            "confirm_password": "different passphrase",
        },
    )

    assert response.status_code == 422
    assert main.read_users()["bob"] == ("research", "")


def test_logout_clears_session_and_password_hash_verification(client):
    client.post("/api/auth/login", json={"username": "alice", "password": "correct horse"})
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401

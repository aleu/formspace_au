import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.group_storage import parse_groups_document
from app.security import hash_password


def write_users_json(users_file, users):
    users_file.write_text(
        json.dumps({"version": 1, "users": users}),
        encoding="utf-8",
    )


def write_groups_json(groups_file, groups):
    groups_file.write_text(
        json.dumps(
            {
                "version": 1,
                "groups": [
                    {"name": name, "models": models}
                    for name, models in groups.items()
                ],
            }
        ),
        encoding="utf-8",
    )


def append_user(username, role="viewer", usergroup="", password_hash=""):
    document = json.loads(main.USERS_FILE.read_text(encoding="utf-8"))
    document["users"].append(
        {
            "username": username,
            "role": role,
            "usergroup": usergroup,
            "password_hash": password_hash,
        }
    )
    write_users_json(main.USERS_FILE, document["users"])


def test_app_loads_the_selected_environment_file(tmp_path):
    env_file = tmp_path / ".env.prod"
    env_file.write_text(
        "\n".join(
            [
                "SESSION_SECRET=0123456789abcdef0123456789abcdef",
                "COOKIE_SECURE=true",
                "CORS_ORIGINS=https://viewer.example.test",
                "USERS_FILE=/var/lib/formspace-prod/.users",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    for key in ("SESSION_SECRET", "COOKIE_SECURE", "CORS_ORIGINS", "USERS_FILE"):
        environment.pop(key, None)
    environment["APP_ENV_FILE"] = str(env_file)
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os; from app import main; "
                "assert main.SESSION_SECRET == '0123456789abcdef0123456789abcdef'; "
                "assert main.CORS_ORIGINS == ['https://viewer.example.test']; "
                "assert str(main.USERS_FILE) == '/var/lib/formspace-prod/.users'; "
                "assert os.environ['COOKIE_SECURE'] == 'true'"
            ),
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


@pytest.fixture
def client(tmp_path, monkeypatch):
    users_file = tmp_path / ".users"
    groups_file = tmp_path / ".groups"
    model_files_dir = tmp_path / "models"
    monkeypatch.setattr(main, "USERS_FILE", users_file)
    monkeypatch.setattr(main, "GROUPS_FILE", groups_file)
    monkeypatch.setattr(main, "MODEL_FILES_DIR", model_files_dir)
    write_users_json(
        users_file,
        [
            {
                "username": "alice",
                "role": "viewer",
                "usergroup": "design-team",
                "password_hash": hash_password("correct horse"),
            },
            {
                "username": "admin",
                "role": "admin",
                "usergroup": "",
                "password_hash": hash_password("admin pass"),
            },
        ],
    )
    write_groups_json(groups_file, {"demo": [], "design-team": []})
    return TestClient(main.app)


def test_login_lists_only_group_models_and_serves_glb(client):
    model_files_dir = main.MODEL_FILES_DIR
    model_files_dir.mkdir()
    (model_files_dir / "sample.glb").write_bytes(b"demo-glb-data")
    (model_files_dir / "chair.glb").write_bytes(b"glb-data")
    (model_files_dir / "secret.glb").write_bytes(b"secret")
    write_groups_json(
        main.GROUPS_FILE,
        {
            "demo": ["sample.glb"],
            "design-team": ["chair.glb"],
            "other-team": ["secret.glb"],
        },
    )

    assert client.get("/api/models").json() == [{"name": "sample.glb"}]
    demo_response = client.get("/api/models/sample.glb")
    assert demo_response.status_code == 200
    assert demo_response.content == b"demo-glb-data"

    login_response = client.post(
        "/api/auth/login", json={"username": "alice", "password": "correct horse"}
    )
    assert login_response.status_code == 200
    assert login_response.json() == {
        "username": "alice",
        "role": "viewer",
        "usergroup": "design-team",
    }
    assert client.get("/api/models").json() == [{"name": "chair.glb"}]

    model_response = client.get("/api/models/chair.glb")
    assert model_response.status_code == 200
    assert model_response.content == b"glb-data"
    assert client.get("/api/models/secret.glb").status_code == 404


def test_demo_models_are_available_without_users_file(client):
    model_files_dir = main.MODEL_FILES_DIR
    model_files_dir.mkdir()
    (model_files_dir / "sample.glb").write_bytes(b"demo-glb-data")
    write_groups_json(main.GROUPS_FILE, {"demo": ["sample.glb"]})
    main.USERS_FILE.unlink()

    assert client.get("/api/models").json() == [{"name": "sample.glb"}]
    assert client.get("/api/models/sample.glb").content == b"demo-glb-data"


def test_write_users_serializes_versioned_json_and_preserves_mode(client):
    main.USERS_FILE.chmod(0o640)

    main.write_users(main.read_users())

    document = json.loads(main.USERS_FILE.read_text(encoding="utf-8"))
    assert document["version"] == 1
    assert {record["username"] for record in document["users"]} == {"admin", "alice"}
    assert main.USERS_FILE.stat().st_mode & 0o777 == 0o640


def test_write_groups_serializes_versioned_json_and_preserves_mode(client):
    main.GROUPS_FILE.chmod(0o640)

    main.write_groups({"demo": ["sample.glb"], "design-team": []})

    document = json.loads(main.GROUPS_FILE.read_text(encoding="utf-8"))
    assert document == {
        "version": 1,
        "groups": [
            {"name": "demo", "models": ["sample.glb"]},
            {"name": "design-team", "models": []},
        ],
    }
    assert main.GROUPS_FILE.stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize(
    "document",
    [
        {"version": 2, "groups": []},
        {"version": 1, "groups": [{"name": "../escape", "models": []}]},
        {"version": 1, "groups": [{"name": "demo", "models": ["../secret.glb"]}]},
        {"version": 1, "groups": [{"name": "demo", "models": ["bad.txt"]}]},
        {"version": 1, "groups": [{"name": "demo", "models": ["a.glb", "a.glb"]}]},
        {
            "version": 1,
            "groups": [
                {"name": "demo", "models": []},
                {"name": "demo", "models": ["model.glb"]},
            ],
        },
    ],
)
def test_group_document_rejects_invalid_names_and_model_entries(client, document):
    with pytest.raises(ValueError):
        parse_groups_document(document)


@pytest.mark.parametrize(
    "document",
    [
        {"version": 2, "users": []},
        {"version": 1, "users": [{"username": "bad user", "role": "viewer", "usergroup": "", "password_hash": ""}]},
        {"version": 1, "users": [{"username": "alice", "role": "owner", "usergroup": "", "password_hash": ""}]},
        {
            "version": 1,
            "users": [
                {"username": "alice", "role": "viewer", "usergroup": "", "password_hash": ""},
                {"username": "alice", "role": "admin", "usergroup": "", "password_hash": ""},
            ],
        },
        {"version": 1, "users": [{"username": "alice", "role": "viewer", "usergroup": ""}]},
    ],
)
def test_read_users_rejects_malformed_json_records(client, document):
    main.USERS_FILE.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(main.HTTPException):
        main.read_users()


def test_group_cannot_reference_models_outside_model_files_dir(client, tmp_path):
    outside_model = tmp_path / "private.glb"
    outside_model.write_bytes(b"private-data")
    write_groups_json(main.GROUPS_FILE, {"demo": ["private.glb"]})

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


def test_signup_supports_provisioned_users_without_a_group(client):
    append_user("bob")

    response = client.post(
        "/api/auth/signup",
        json={
            "username": "bob",
            "password": "new passphrase",
            "confirm_password": "new passphrase",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "username": "bob",
        "role": "viewer",
        "usergroup": "",
    }
    assert client.get("/api/auth/me").json() == response.json()
    assert client.get("/api/models").json() == []
    assert "viewer" not in main.read_groups()
    users = main.read_users()
    assert users["bob"].usergroup == ""
    assert users["bob"].role == "viewer"
    assert main.verify_password("new passphrase", users["bob"].password_hash)


def test_signup_sets_password_for_provisioned_user_and_signs_in(client):
    append_user("bob", usergroup="research")
    write_groups_json(main.GROUPS_FILE, {"demo": [], "design-team": [], "research": []})

    response = client.post(
        "/api/auth/signup",
        json={
            "username": "bob",
            "password": "new passphrase",
            "confirm_password": "new passphrase",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "username": "bob",
        "role": "viewer",
        "usergroup": "research",
    }
    assert client.get("/api/auth/me").json() == response.json()
    users = main.read_users()
    assert users["bob"].usergroup == "research"
    assert users["bob"].role == "viewer"
    assert main.verify_password("new passphrase", users["bob"].password_hash)


def test_role_only_admin_provision_has_no_group(client):
    append_user("first.admin", role="admin")

    assert main.read_users()["first.admin"] == main.AccountRecord(
        role="admin",
        usergroup="",
        password_hash="",
    )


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
    append_user("bob", usergroup="research")

    response = client.post(
        "/api/auth/signup",
        json={
            "username": "bob",
            "password": "new passphrase",
            "confirm_password": "different passphrase",
        },
    )

    assert response.status_code == 422
    assert main.read_users()["bob"] == main.AccountRecord(
        role="viewer",
        usergroup="research",
        password_hash="",
    )


def test_logout_clears_session_and_password_hash_verification(client):
    client.post("/api/auth/login", json={"username": "alice", "password": "correct horse"})
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def sign_in_admin(client):
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "admin pass"},
    )
    assert response.status_code == 200
    assert response.json()["role"] == "admin"


def test_admin_only_management_and_public_user_data(client):
    assert client.get("/api/admin/users").status_code == 401
    client.post("/api/auth/login", json={"username": "alice", "password": "correct horse"})
    assert client.get("/api/admin/users").status_code == 403

    sign_in_admin(client)
    response = client.get("/api/admin/users")

    assert response.status_code == 200
    assert {user["username"]: user["role"] for user in response.json()} == {
        "admin": "admin",
        "alice": "viewer",
    }
    assert "password_hash" not in response.text


def test_admin_provisions_and_group_removal_clears_user_membership(client):
    sign_in_admin(client)
    assert client.post("/api/admin/groups", json={"name": "team-blue"}).status_code == 201

    created = client.post(
        "/api/admin/users",
        json={"username": "new.viewer", "role": "viewer", "usergroup": "team-blue"},
    )
    assert created.status_code == 201
    assert created.json()["password_set"] is False
    assert main.read_users()["new.viewer"].password_hash == ""
    assert main.read_users()["new.viewer"].usergroup == "team-blue"
    another_created = client.post(
        "/api/admin/users",
        json={"username": "another.viewer", "role": "viewer", "usergroup": "team-blue"},
    )
    assert another_created.status_code == 201

    deleted = client.delete("/api/admin/groups/team-blue")
    assert deleted.status_code == 204
    assert "team-blue" not in main.read_groups()
    assert main.read_users()["new.viewer"].usergroup == ""
    assert main.read_users()["another.viewer"].usergroup == ""


def test_admin_signup_keeps_provisioned_role_and_empty_group(client):
    append_user("first.admin", role="admin")

    response = client.post(
        "/api/auth/signup",
        json={
            "username": "first.admin",
            "password": "new passphrase",
            "confirm_password": "new passphrase",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "username": "first.admin",
        "role": "admin",
        "usergroup": "",
    }


def test_admin_cannot_remove_or_demote_self_or_last_admin(client):
    sign_in_admin(client)
    assert client.delete("/api/admin/users/admin").status_code == 409
    assert client.put(
        "/api/admin/users/admin",
        json={"role": "viewer", "usergroup": "design-team"},
    ).status_code == 409


def test_admin_can_demote_or_remove_another_admin_without_locking_out(client):
    append_user("other-admin", role="admin", password_hash=hash_password("other pass"))
    sign_in_admin(client)

    update = client.put(
        "/api/admin/users/other-admin",
        json={"role": "viewer", "usergroup": "design-team"},
    )
    delete = client.delete("/api/admin/users/other-admin")

    assert update.status_code == 200
    assert update.json()["role"] == "viewer"
    assert delete.status_code == 204


def test_model_management_upload_assignments_and_delete_cleans_group_memberships(client):
    sign_in_admin(client)
    assert client.post("/api/admin/groups", json={"name": "team-blue"}).status_code == 201
    assert client.post("/api/admin/groups", json={"name": "team-green"}).status_code == 201

    upload = client.post(
        "/api/admin/models",
        files={"file": ("sample.glb", b"glTFbinary-data", "model/gltf-binary")},
    )
    assert upload.status_code == 201
    assert upload.json() == {"name": "sample.glb", "groups": []}

    linked = client.put("/api/admin/groups/team-blue/models/sample.glb")
    assert linked.status_code == 204
    assert client.put("/api/admin/groups/team-green/models/sample.glb").status_code == 204
    assert client.get("/api/admin/models").json() == [
        {"name": "sample.glb", "groups": ["team-blue", "team-green"]}
    ]

    deleted = client.delete("/api/admin/models/sample.glb")
    assert deleted.status_code == 204
    assert not (main.MODEL_FILES_DIR / "sample.glb").exists()
    assert main.read_groups() == {"demo": [], "design-team": [], "team-blue": [], "team-green": []}


def test_model_upload_rejects_invalid_glb_and_viewers_cannot_manage(client):
    sign_in_admin(client)
    invalid = client.post(
        "/api/admin/models",
        files={"file": ("invalid.glb", b"not-glb", "model/gltf-binary")},
    )
    assert invalid.status_code == 422

    client.post("/api/auth/login", json={"username": "alice", "password": "correct horse"})
    forbidden = client.post(
        "/api/admin/models",
        files={"file": ("valid.glb", b"glTFbinary-data", "model/gltf-binary")},
    )
    assert forbidden.status_code == 403

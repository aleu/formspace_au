import json
import logging
import os
import re
import tempfile
import threading
from pathlib import Path
from stat import S_IMODE
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from dotenv import load_dotenv

from app.security import hash_password, verify_password
from app.group_storage import parse_groups_document, write_groups_document
from app.user_storage import (
    AccountRecord,
    GROUP_PATTERN,
    USERNAME_PATTERN,
    UserRole,
    parse_users_document,
    write_users_document,
)

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_ENV_FILE = os.environ.get("APP_ENV_FILE")
if APP_ENV_FILE:
    env_file = Path(APP_ENV_FILE)
    if not env_file.is_file():
        raise FileNotFoundError(f"Configured environment file does not exist: {env_file}")
    if not os.access(env_file, os.R_OK):
        raise PermissionError(f"Configured environment file is not readable: {env_file}")
else:
    env_file = PROJECT_ROOT / ".env"
load_dotenv(env_file)
USERS_FILE = Path(os.environ.get("USERS_FILE", PROJECT_ROOT / ".users"))
GROUPS_FILE = Path(os.environ.get("GROUPS_FILE", PROJECT_ROOT / ".groups"))
MODEL_FILES_DIR = Path(os.environ.get("MODELS_DIR", PROJECT_ROOT / "models"))
SESSION_SECRET = os.environ.get(
    "SESSION_SECRET", "development-only-change-this-session-secret"
)
CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
MODEL_NAME_PATTERN = re.compile(r"[^/\\]+\.glb\Z", re.IGNORECASE)
MAX_MODEL_SIZE = 500 * 1024 * 1024
USERS_LOCK = threading.RLock()
GROUPS_LOCK = threading.RLock()
MODEL_FILES_LOCK = threading.RLock()

app = FastAPI(title="Formspace 3D Viewer API", version="1.0.0")
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="formspace_session",
    max_age=60 * 60 * 12,
    same_site="lax",
    https_only=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


class SignupRequest(LoginRequest):
    confirm_password: str = Field(min_length=1, max_length=1024)


class User(BaseModel):
    username: str
    role: UserRole
    usergroup: str


class UserProvisionRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    role: UserRole = "viewer"
    usergroup: str = ""


class UserUpdateRequest(BaseModel):
    role: UserRole
    usergroup: str = ""


class GroupCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class ManagedUser(BaseModel):
    username: str
    role: UserRole
    usergroup: str
    password_set: bool


class ManagedGroup(BaseModel):
    name: str
    assigned_users: list[str]


class ManagedModel(BaseModel):
    name: str
    groups: list[str]


def read_users() -> dict[str, AccountRecord]:
    try:
        with USERS_FILE.open("r", encoding="utf-8") as file:
            return parse_users_document(json.load(file))
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=503,
            detail="No .users file is configured. Create one in the project root.",
        ) from error
    except json.JSONDecodeError as error:
        logger.exception("Could not read the configured users file")
        raise HTTPException(status_code=500, detail="Could not read the .users file.") from error
    except ValueError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    except (OSError, UnicodeError) as error:
        logger.exception("Could not read the configured users file")
        raise HTTPException(status_code=500, detail="Could not read the .users file.") from error


def write_users(users: dict[str, AccountRecord]) -> None:
    temporary_path: Path | None = None
    try:
        file_mode = S_IMODE(USERS_FILE.stat().st_mode)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=USERS_FILE.parent,
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            write_users_document(file, users)
        os.chmod(temporary_path, file_mode)
        os.replace(temporary_path, USERS_FILE)
    except OSError as error:
        logger.exception("Could not update the configured users file")
        raise HTTPException(status_code=500, detail="Could not update the .users file.") from error
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove temporary users file %s", temporary_path)


def read_groups() -> dict[str, list[str]]:
    try:
        with GROUPS_FILE.open("r", encoding="utf-8") as file:
            return parse_groups_document(json.load(file))
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=503,
            detail="No .groups file is configured. Create one during setup.",
        ) from error
    except json.JSONDecodeError as error:
        logger.exception("Could not read the configured groups file")
        raise HTTPException(status_code=500, detail="Could not read the .groups file.") from error
    except ValueError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    except (OSError, UnicodeError) as error:
        logger.exception("Could not read the configured groups file")
        raise HTTPException(status_code=500, detail="Could not read the .groups file.") from error


def write_groups(groups: dict[str, list[str]]) -> None:
    temporary_path: Path | None = None
    try:
        file_mode = S_IMODE(GROUPS_FILE.stat().st_mode)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=GROUPS_FILE.parent,
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            write_groups_document(file, groups)
        os.chmod(temporary_path, file_mode)
        os.replace(temporary_path, GROUPS_FILE)
    except OSError as error:
        logger.exception("Could not update the configured groups file")
        raise HTTPException(status_code=500, detail="Could not update the .groups file.") from error
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove temporary groups file %s", temporary_path)


def authenticated_user(request: Request) -> User:
    username = request.session.get("username")
    if not isinstance(username, str):
        raise HTTPException(status_code=401, detail="Sign in to access the model library.")
    user = read_users().get(username)
    if user is None:
        request.session.clear()
        raise HTTPException(status_code=401, detail="Sign in to access the model library.")
    return User(username=username, role=user.role, usergroup=user.usergroup)


CurrentUser = Annotated[User, Depends(authenticated_user)]


def admin_user(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return user


AdminUser = Annotated[User, Depends(admin_user)]


def optional_authenticated_user(request: Request) -> User | None:
    username = request.session.get("username")
    if not isinstance(username, str):
        return None
    user = read_users().get(username)
    if user is None:
        request.session.clear()
        return None
    return User(username=username, role=user.role, usergroup=user.usergroup)


OptionalCurrentUser = Annotated[User | None, Depends(optional_authenticated_user)]


def resolve_model_asset(filename: str) -> Path | None:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        return None
    models_root = MODEL_FILES_DIR.resolve()
    model_path = models_root / filename
    try:
        if model_path.is_symlink() or not model_path.is_file():
            return None
        resolved_model = model_path.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if resolved_model.parent != models_root:
        return None
    return resolved_model


def validate_usergroup(role: UserRole, usergroup: str) -> None:
    if not usergroup:
        return
    if not GROUP_PATTERN.fullmatch(usergroup):
        raise HTTPException(status_code=422, detail="A valid group is required.")
    if usergroup not in read_groups():
        raise HTTPException(status_code=422, detail="Select an existing group.")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/auth/login")
def login(credentials: LoginRequest, request: Request) -> User:
    account = read_users().get(credentials.username)
    if (
        account is None
        or not account.password_hash
        or not verify_password(credentials.password, account.password_hash)
    ):
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    request.session.clear()
    request.session["username"] = credentials.username
    return User(
        username=credentials.username,
        role=account.role,
        usergroup=account.usergroup,
    )


@app.post("/api/auth/signup")
def signup(credentials: SignupRequest, request: Request) -> User:
    with USERS_LOCK:
        users = read_users()
        account = users.get(credentials.username)
        if account is None:
            raise HTTPException(status_code=401, detail="This username is not provisioned.")
        if account.password_hash:
            raise HTTPException(status_code=409, detail="This username already has a password.")
        if credentials.password != credentials.confirm_password:
            raise HTTPException(status_code=422, detail="Passwords do not match.")
        users[credentials.username] = AccountRecord(
            role=account.role,
            usergroup=account.usergroup,
            password_hash=hash_password(credentials.password),
        )
        write_users(users)

    request.session.clear()
    request.session["username"] = credentials.username
    return User(
        username=credentials.username,
        role=account.role,
        usergroup=account.usergroup,
    )


@app.get("/api/auth/me")
def me(user: CurrentUser) -> User:
    return user


@app.post("/api/auth/logout")
def logout(request: Request) -> Response:
    request.session.clear()
    return Response(status_code=204)


@app.get("/api/admin/groups", response_model=list[ManagedGroup])
def admin_list_groups(admin: AdminUser) -> list[ManagedGroup]:
    accounts = read_users()
    groups = read_groups()
    return [
        ManagedGroup(
            name=name,
            assigned_users=sorted(
                username
                for username, account in accounts.items()
                if account.usergroup == name
            ),
        )
        for name in sorted(groups, key=str.casefold)
    ]


@app.post("/api/admin/groups", response_model=ManagedGroup, status_code=201)
def admin_create_group(request: GroupCreateRequest, admin: AdminUser) -> ManagedGroup:
    if not GROUP_PATTERN.fullmatch(request.name):
        raise HTTPException(status_code=422, detail="Enter a valid group name.")
    with GROUPS_LOCK, MODEL_FILES_LOCK:
        groups = read_groups()
        if request.name in groups:
            raise HTTPException(status_code=409, detail="That group already exists.")
        groups[request.name] = []
        write_groups(groups)
    return ManagedGroup(name=request.name, assigned_users=[])


@app.delete("/api/admin/groups/{group_name}", status_code=204)
def admin_delete_group(group_name: str, admin: AdminUser) -> Response:
    if not GROUP_PATTERN.fullmatch(group_name):
        raise HTTPException(status_code=404, detail="Model group not found.")
    with USERS_LOCK, GROUPS_LOCK, MODEL_FILES_LOCK:
        groups = read_groups()
        if group_name not in groups:
            raise HTTPException(status_code=404, detail="Model group not found.")
        accounts = read_users()
        updated_accounts = {
            username: AccountRecord(
                role=account.role,
                usergroup="" if account.usergroup == group_name else account.usergroup,
                password_hash=account.password_hash,
            )
            for username, account in accounts.items()
        }
        updated_groups = groups.copy()
        del updated_groups[group_name]
        write_groups(updated_groups)
        if updated_accounts != accounts:
            try:
                write_users(updated_accounts)
            except HTTPException:
                try:
                    write_groups(groups)
                except HTTPException:
                    logger.exception("Could not restore group %s after user update failed", group_name)
                raise
    return Response(status_code=204)


@app.get("/api/admin/users", response_model=list[ManagedUser])
def admin_list_users(admin: AdminUser) -> list[ManagedUser]:
    accounts = read_users()
    return [
        ManagedUser(
            username=username,
            role=account.role,
            usergroup=account.usergroup,
            password_set=bool(account.password_hash),
        )
        for username, account in sorted(accounts.items(), key=lambda item: item[0].casefold())
    ]


@app.post("/api/admin/users", response_model=ManagedUser, status_code=201)
def admin_create_user(request: UserProvisionRequest, admin: AdminUser) -> ManagedUser:
    username = request.username.strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise HTTPException(status_code=422, detail="Enter a valid username.")
    with USERS_LOCK, GROUPS_LOCK:
        validate_usergroup(request.role, request.usergroup)
        users = read_users()
        if username in users:
            raise HTTPException(status_code=409, detail="That username already exists.")
        account = AccountRecord(
            role=request.role,
            usergroup=request.usergroup,
            password_hash="",
        )
        users[username] = account
        write_users(users)
    return ManagedUser(
        username=username,
        role=account.role,
        usergroup=account.usergroup,
        password_set=False,
    )


@app.put("/api/admin/users/{username}", response_model=ManagedUser)
def admin_update_user(
    username: str,
    request: UserUpdateRequest,
    admin: AdminUser,
) -> ManagedUser:
    with USERS_LOCK, GROUPS_LOCK:
        users = read_users()
        account = users.get(username)
        if account is None:
            raise HTTPException(status_code=404, detail="User not found.")
        if username == admin.username and request.role != "admin":
            raise HTTPException(status_code=409, detail="You cannot remove your own administrator role.")
        if account.role == "admin" and request.role != "admin":
            admin_count = sum(user.role == "admin" for user in users.values())
            if admin_count <= 1:
                raise HTTPException(status_code=409, detail="The last administrator cannot be demoted.")
        validate_usergroup(request.role, request.usergroup)
        updated_account = AccountRecord(
            role=request.role,
            usergroup=request.usergroup,
            password_hash=account.password_hash,
        )
        users[username] = updated_account
        write_users(users)
    return ManagedUser(
        username=username,
        role=updated_account.role,
        usergroup=updated_account.usergroup,
        password_set=bool(updated_account.password_hash),
    )


@app.delete("/api/admin/users/{username}", status_code=204)
def admin_delete_user(username: str, admin: AdminUser) -> Response:
    with USERS_LOCK:
        users = read_users()
        account = users.get(username)
        if account is None:
            raise HTTPException(status_code=404, detail="User not found.")
        if username == admin.username:
            raise HTTPException(status_code=409, detail="You cannot remove your own account.")
        if account.role == "admin":
            admin_count = sum(user.role == "admin" for user in users.values())
            if admin_count <= 1:
                raise HTTPException(status_code=409, detail="The last administrator cannot be removed.")
        del users[username]
        write_users(users)
    return Response(status_code=204)


@app.get("/api/admin/models", response_model=list[ManagedModel])
def admin_list_models(admin: AdminUser) -> list[ManagedModel]:
    models_root = MODEL_FILES_DIR.resolve()
    if not models_root.is_dir():
        return []
    try:
        model_files = sorted(
            (
                path
                for path in models_root.iterdir()
                if path.suffix.lower() == ".glb"
                and not path.is_symlink()
                and path.is_file()
            ),
            key=lambda path: path.name.casefold(),
        )
        groups = read_groups()
        return [
            ManagedModel(
                name=model_file.name,
                groups=sorted(
                    group_name
                    for group_name, filenames in groups.items()
                    if model_file.name in filenames
                ),
            )
            for model_file in model_files
        ]
    except OSError as error:
        logger.exception("Could not list model assets")
        raise HTTPException(status_code=500, detail="Could not list model assets.") from error


@app.post("/api/admin/models", response_model=ManagedModel, status_code=201)
def admin_upload_model(admin: AdminUser, file: UploadFile = File(...)) -> ManagedModel:
    filename = file.filename or ""
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        raise HTTPException(status_code=422, detail="Upload a file with a valid .glb filename.")
    temporary_path: Path | None = None
    try:
        MODEL_FILES_DIR.mkdir(parents=True, exist_ok=True)
        destination = MODEL_FILES_DIR.resolve() / filename
        with MODEL_FILES_LOCK:
            if destination.exists() or destination.is_symlink():
                raise HTTPException(status_code=409, detail="A model with that filename already exists.")
            with tempfile.NamedTemporaryFile(
                "wb",
                prefix=".upload-",
                dir=destination.parent,
                delete=False,
            ) as output:
                temporary_path = Path(output.name)
                total_size = 0
                header = bytearray()
                while chunk := file.file.read(1024 * 1024):
                    total_size += len(chunk)
                    if total_size > MAX_MODEL_SIZE:
                        raise HTTPException(status_code=413, detail="The model file exceeds the 500 MB limit.")
                    if len(header) < 4:
                        header.extend(chunk[: 4 - len(header)])
                    output.write(chunk)
                if header != b"glTF":
                    raise HTTPException(status_code=422, detail="The upload is not a valid GLB file.")
            os.link(temporary_path, destination)
    except FileExistsError as error:
        raise HTTPException(status_code=409, detail="A model with that filename already exists.") from error
    except OSError as error:
        logger.exception("Could not upload model %s", filename)
        raise HTTPException(status_code=500, detail="Could not upload the model.") from error
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove temporary model file %s", temporary_path)
    return ManagedModel(name=filename, groups=[])


@app.delete("/api/admin/models/{filename}", status_code=204)
def admin_delete_model(filename: str, admin: AdminUser) -> Response:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Model not found.")
    with GROUPS_LOCK, MODEL_FILES_LOCK:
        delete_model_asset(filename)
    return Response(status_code=204)


def delete_model_asset(filename: str) -> None:
    model_path = resolve_model_asset(filename)
    if model_path is None:
        raise HTTPException(status_code=404, detail="Model not found.")

    groups = read_groups()
    updated_groups = {
        group_name: [model for model in models if model != filename]
        for group_name, models in groups.items()
    }
    if updated_groups != groups:
        write_groups(updated_groups)
    try:
        model_path.unlink()
    except OSError as error:
        if updated_groups != groups:
            try:
                write_groups(groups)
            except HTTPException:
                logger.exception("Could not restore group references after deleting model %s failed", filename)
        logger.exception("Could not delete model %s", filename)
        raise HTTPException(status_code=500, detail="Could not delete the model.") from error


@app.put(
    "/api/admin/groups/{group_name}/models/{filename}",
    status_code=204,
)
def admin_link_model(group_name: str, filename: str, admin: AdminUser) -> Response:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Model not found.")
    with GROUPS_LOCK, MODEL_FILES_LOCK:
        groups = read_groups()
        models = groups.get(group_name)
        if models is None:
            raise HTTPException(status_code=404, detail="Model group not found.")
        if resolve_model_asset(filename) is None:
            raise HTTPException(status_code=404, detail="Model not found.")
        if filename in models:
            raise HTTPException(status_code=409, detail="That model is already assigned to the group.")
        groups[group_name] = [*models, filename]
        write_groups(groups)
    return Response(status_code=204)


@app.delete(
    "/api/admin/groups/{group_name}/models/{filename}",
    status_code=204,
)
def admin_unlink_model(group_name: str, filename: str, admin: AdminUser) -> Response:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Model not found in group.")
    with GROUPS_LOCK:
        groups = read_groups()
        models = groups.get(group_name)
        if models is None or filename not in models:
            raise HTTPException(status_code=404, detail="Model not found in group.")
        groups[group_name] = [model for model in models if model != filename]
        write_groups(groups)
    return Response(status_code=204)


@app.get("/api/models")
def list_models(user: OptionalCurrentUser) -> list[dict[str, str]]:
    if user is not None and not user.usergroup:
        return []
    group_name = user.usergroup if user else "demo"
    groups = read_groups()
    files = [
        {"name": filename}
        for filename in groups.get(group_name, [])
        if resolve_model_asset(filename) is not None
    ]
    return sorted(files, key=lambda model: model["name"].casefold())


@app.get("/api/models/{filename}")
def get_model(filename: str, user: OptionalCurrentUser) -> FileResponse:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Model not found.")
    if user is not None and not user.usergroup:
        raise HTTPException(status_code=404, detail="Model not found.")
    group_name = user.usergroup if user else "demo"
    if filename not in read_groups().get(group_name, []):
        raise HTTPException(status_code=404, detail="Model not found.")
    model_path = resolve_model_asset(filename)
    if model_path is None:
        raise HTTPException(status_code=404, detail="Model not found.")
    return FileResponse(
        model_path,
        media_type="model/gltf-binary",
        filename=filename,
    )

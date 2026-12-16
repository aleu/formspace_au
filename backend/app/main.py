import csv
import logging
import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from stat import S_IMODE
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from dotenv import load_dotenv

from app.security import hash_password, verify_password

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
GROUPS_DIR = Path(os.environ.get("GROUPS_DIR", PROJECT_ROOT / "groups"))
MODEL_FILES_DIR = Path(os.environ.get("MODELS_DIR", PROJECT_ROOT / "models"))
SESSION_SECRET = os.environ.get(
    "SESSION_SECRET", "development-only-change-this-session-secret"
)
CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
GROUP_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
MODEL_NAME_PATTERN = re.compile(r"[^/\\]+\.glb\Z", re.IGNORECASE)
MAX_MODEL_SIZE = 500 * 1024 * 1024
UserRole = Literal["admin", "viewer"]
USERS_LOCK = threading.RLock()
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


@dataclass(frozen=True)
class AccountRecord:
    role: UserRole
    usergroup: str
    password_hash: str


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
    users: dict[str, AccountRecord] = {}
    try:
        with USERS_FILE.open("r", encoding="utf-8", newline="") as file:
            for row in csv.reader(file):
                if not row or (len(row) == 1 and not row[0].strip()):
                    continue
                if len(row) not in (2, 3, 4):
                    raise HTTPException(
                        status_code=500,
                        detail="The .users file contains a row with an invalid format.",
                    )
                values = [value.strip() for value in row]
                if values[:4] == ["username", "role", "usergroup", "password_hash"]:
                    continue
                if values[:2] == ["username", "usergroup"]:
                    continue
                if len(values) == 4:
                    username, role_value, usergroup, password_hash = values
                elif len(values) == 3 and values[1] in ("admin", "viewer") and not values[2].startswith("scrypt$"):
                    username, role_value, usergroup = values
                    password_hash = ""
                elif len(values) == 3:
                    username, usergroup, password_hash = values
                    role_value = "viewer"
                else:
                    password_hash = ""
                    username, second_value = values
                    if second_value in ("admin", "viewer"):
                        role_value = second_value
                        usergroup = ""
                    else:
                        role_value = "viewer"
                        usergroup = second_value
                if role_value not in ("admin", "viewer"):
                    raise HTTPException(
                        status_code=500,
                        detail="The .users file contains an invalid role.",
                    )
                role: UserRole = "admin" if role_value == "admin" else "viewer"
                valid_group = not usergroup or bool(GROUP_PATTERN.fullmatch(usergroup))
                if not username or not USERNAME_PATTERN.fullmatch(username) or not valid_group:
                    raise HTTPException(
                        status_code=500,
                        detail="The .users file contains an invalid username or usergroup.",
                    )
                if username in users:
                    raise HTTPException(
                        status_code=500,
                        detail="The .users file contains a duplicate username.",
                    )
                users[username] = AccountRecord(role, usergroup, password_hash)
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=503,
            detail="No .users file is configured. Create one in the project root.",
        ) from error
    except (OSError, UnicodeError, csv.Error) as error:
        logger.exception("Could not read the configured users file")
        raise HTTPException(status_code=500, detail="Could not read the .users file.") from error
    return users


def write_users(users: dict[str, AccountRecord]) -> None:
    temporary_path: Path | None = None
    try:
        file_mode = S_IMODE(USERS_FILE.stat().st_mode)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="",
            dir=USERS_FILE.parent,
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            writer = csv.writer(file)
            for username, account in users.items():
                writer.writerow(
                    [username, account.role, account.usergroup, account.password_hash]
                )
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


def model_group_directory(usergroup: str) -> Path:
    groups_root = GROUPS_DIR.resolve()
    group_dir = groups_root / usergroup
    try:
        group_dir.mkdir(parents=True, exist_ok=True)
        resolved_group = group_dir.resolve(strict=True)
    except OSError as error:
        logger.exception("Could not access model group %s", usergroup)
        raise HTTPException(status_code=500, detail="Could not access the model library.") from error
    if resolved_group != group_dir:
        raise HTTPException(status_code=500, detail="The model group folder is not a valid directory.")
    return resolved_group


def resolve_model_reference(reference: Path) -> Path | None:
    if not reference.is_symlink():
        return None
    try:
        resolved_model = reference.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    models_root = MODEL_FILES_DIR.resolve()
    if (
        not resolved_model.is_relative_to(models_root)
        or resolved_model.suffix.lower() != ".glb"
        or not resolved_model.is_file()
    ):
        return None
    return resolved_model


def existing_group_directories() -> dict[str, Path]:
    if not GROUPS_DIR.exists():
        return {}
    groups_root = GROUPS_DIR.resolve()
    try:
        return {
            entry.name: entry
            for entry in groups_root.iterdir()
            if GROUP_PATTERN.fullmatch(entry.name)
            and not entry.is_symlink()
            and entry.is_dir()
            and entry.resolve(strict=True) == entry
        }
    except OSError as error:
        logger.exception("Could not list model groups")
        raise HTTPException(status_code=500, detail="Could not list model groups.") from error


def existing_group_directory(group_name: str) -> Path:
    if not GROUP_PATTERN.fullmatch(group_name):
        raise HTTPException(status_code=404, detail="Model group not found.")
    group_dir = GROUPS_DIR.resolve() / group_name
    try:
        if group_dir.is_symlink() or not group_dir.is_dir():
            raise HTTPException(status_code=404, detail="Model group not found.")
        if group_dir.resolve(strict=True) != group_dir:
            raise HTTPException(status_code=404, detail="Model group not found.")
    except OSError as error:
        raise HTTPException(status_code=404, detail="Model group not found.") from error
    return group_dir


def validate_usergroup(role: UserRole, usergroup: str) -> None:
    if not usergroup:
        return
    if not GROUP_PATTERN.fullmatch(usergroup):
        raise HTTPException(status_code=422, detail="A valid group is required.")
    if usergroup not in existing_group_directories():
        raise HTTPException(status_code=422, detail="Select an existing group.")


def managed_group_models(group_name: str, group_dir: Path) -> list[str]:
    linked_models: list[str] = []
    try:
        for entry in group_dir.iterdir():
            if entry.suffix.lower() == ".glb" and resolve_model_reference(entry):
                linked_models.append(entry.name)
    except OSError as error:
        logger.exception("Could not list models for group %s", group_name)
        raise HTTPException(status_code=500, detail="Could not list model links.") from error
    return sorted(linked_models, key=str.casefold)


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
    group_names = set(existing_group_directories())
    group_names.update(
        account.usergroup for account in accounts.values() if account.usergroup
    )
    return [
        ManagedGroup(
            name=name,
            assigned_users=sorted(
                username
                for username, account in accounts.items()
                if account.usergroup == name
            ),
        )
        for name in sorted(group_names, key=str.casefold)
    ]


@app.post("/api/admin/groups", response_model=ManagedGroup, status_code=201)
def admin_create_group(request: GroupCreateRequest, admin: AdminUser) -> ManagedGroup:
    if not GROUP_PATTERN.fullmatch(request.name):
        raise HTTPException(status_code=422, detail="Enter a valid group name.")
    try:
        with USERS_LOCK, MODEL_FILES_LOCK:
            GROUPS_DIR.mkdir(parents=True, exist_ok=True)
            groups_root = GROUPS_DIR.resolve()
            group_dir = groups_root / request.name
            if group_dir.exists() or group_dir.is_symlink():
                raise HTTPException(status_code=409, detail="That group already exists.")
            group_dir.mkdir()
    except OSError as error:
        logger.exception("Could not create group %s", request.name)
        raise HTTPException(status_code=500, detail="Could not create the group.") from error
    return ManagedGroup(name=request.name, assigned_users=[])


@app.delete("/api/admin/groups/{group_name}", status_code=204)
def admin_delete_group(group_name: str, admin: AdminUser) -> Response:
    if not GROUP_PATTERN.fullmatch(group_name):
        raise HTTPException(status_code=404, detail="Model group not found.")
    with USERS_LOCK, MODEL_FILES_LOCK:
        accounts = read_users()
        updated_accounts = {
            username: AccountRecord(
                role=account.role,
                usergroup="" if account.usergroup == group_name else account.usergroup,
                password_hash=account.password_hash,
            )
            for username, account in accounts.items()
        }
        group_dir = GROUPS_DIR.resolve() / group_name
        if group_dir.is_symlink() or not group_dir.is_dir():
            raise HTTPException(status_code=404, detail="Model group not found.")
        try:
            if group_dir.resolve(strict=True) != group_dir:
                raise HTTPException(status_code=404, detail="Model group not found.")
        except OSError as error:
            logger.exception("Could not remove group %s", group_name)
            raise HTTPException(status_code=500, detail="Could not remove the group.") from error
        if updated_accounts != accounts:
            write_users(updated_accounts)
        try:
            shutil.rmtree(group_dir)
        except OSError as error:
            logger.exception("Could not remove group %s", group_name)
            raise HTTPException(status_code=500, detail="Could not remove the group.") from error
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
    with USERS_LOCK:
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
    with USERS_LOCK:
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
        groups = existing_group_directories()
        return [
            ManagedModel(
                name=model_file.name,
                groups=sorted(
                    group_name
                    for group_name, group_dir in groups.items()
                    if resolve_model_reference(group_dir / model_file.name)
                    == model_file.resolve()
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
    with MODEL_FILES_LOCK:
        delete_model_asset(filename)
    return Response(status_code=204)


def delete_model_asset(filename: str) -> None:
    models_root = MODEL_FILES_DIR.resolve()
    model_path = models_root / filename
    try:
        resolved_model = model_path.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise HTTPException(status_code=404, detail="Model not found.") from error
    if (
        model_path.is_symlink()
        or resolved_model.parent != models_root
        or not resolved_model.is_file()
    ):
        raise HTTPException(status_code=404, detail="Model not found.")

    references: list[Path] = []
    for group_dir in existing_group_directories().values():
        try:
            for entry in group_dir.iterdir():
                if not entry.is_symlink():
                    continue
                try:
                    linked_model = entry.resolve(strict=False)
                except (OSError, RuntimeError):
                    continue
                if linked_model == resolved_model:
                    references.append(entry)
        except OSError as error:
            logger.exception("Could not inspect model links in %s", group_dir.name)
            raise HTTPException(status_code=500, detail="Could not inspect model links.") from error

    removed_references: list[Path] = []
    try:
        for reference in references:
            reference.unlink()
            removed_references.append(reference)
        resolved_model.unlink()
    except OSError as error:
        for reference in removed_references:
            try:
                reference.symlink_to(os.path.relpath(resolved_model, reference.parent))
            except OSError:
                logger.exception("Could not restore model link %s", reference)
        logger.exception("Could not delete model %s", filename)
        raise HTTPException(status_code=500, detail="Could not delete the model and its group links.") from error


@app.put(
    "/api/admin/groups/{group_name}/models/{filename}",
    status_code=204,
)
def admin_link_model(group_name: str, filename: str, admin: AdminUser) -> Response:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Model not found.")
    with MODEL_FILES_LOCK:
        group_dir = existing_group_directory(group_name)
        models_root = MODEL_FILES_DIR.resolve()
        model_path = models_root / filename
        if model_path.is_symlink() or not model_path.is_file():
            raise HTTPException(status_code=404, detail="Model not found.")
        link_path = group_dir / filename
        if link_path.exists() or link_path.is_symlink():
            raise HTTPException(status_code=409, detail="That model is already linked to the group.")
        try:
            link_path.symlink_to(os.path.relpath(model_path, group_dir))
        except OSError as error:
            logger.exception("Could not link model %s to group %s", filename, group_name)
            raise HTTPException(status_code=500, detail="Could not link the model to the group.") from error
    return Response(status_code=204)


@app.delete(
    "/api/admin/groups/{group_name}/models/{filename}",
    status_code=204,
)
def admin_unlink_model(group_name: str, filename: str, admin: AdminUser) -> Response:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Model link not found.")
    with MODEL_FILES_LOCK:
        group_dir = existing_group_directory(group_name)
        link_path = group_dir / filename
        if not link_path.is_symlink():
            raise HTTPException(status_code=404, detail="Model link not found.")
        try:
            link_path.unlink()
        except OSError as error:
            logger.exception("Could not remove model link %s from group %s", filename, group_name)
            raise HTTPException(status_code=500, detail="Could not remove the model link.") from error
    return Response(status_code=204)


@app.get("/api/models")
def list_models(user: OptionalCurrentUser) -> list[dict[str, str]]:
    if user is not None and not user.usergroup:
        return []
    group_dir = model_group_directory(user.usergroup if user else "demo")
    group_name = user.usergroup if user else "demo"
    try:
        files = [
            {"name": file.name}
            for file in group_dir.iterdir()
            if file.suffix.lower() == ".glb"
            and resolve_model_reference(file) is not None
        ]
    except OSError as error:
        logger.exception("Could not list models for group %s", group_name)
        raise HTTPException(status_code=500, detail="Could not list the model library.") from error
    return sorted(files, key=lambda model: model["name"].casefold())


@app.get("/api/models/{filename}")
def get_model(filename: str, user: OptionalCurrentUser) -> FileResponse:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Model not found.")
    if user is not None and not user.usergroup:
        raise HTTPException(status_code=404, detail="Model not found.")
    group_dir = model_group_directory(user.usergroup if user else "demo")
    model_path = group_dir / filename
    resolved_model = resolve_model_reference(model_path)
    if resolved_model is None:
        raise HTTPException(status_code=404, detail="Model not found.")
    return FileResponse(
        resolved_model,
        media_type="model/gltf-binary",
        filename=filename,
    )

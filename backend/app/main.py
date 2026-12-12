import csv
import logging
import os
import re
import tempfile
from pathlib import Path
from stat import S_IMODE
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from dotenv import load_dotenv

from app.security import hash_password, verify_password

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")
USERS_FILE = Path(os.environ.get("USERS_FILE", PROJECT_ROOT / ".users"))
GROUPS_DIR = Path(os.environ.get("GROUPS_DIR", PROJECT_ROOT / "groups"))
MODEL_FILES_DIR = PROJECT_ROOT / "models"
SESSION_SECRET = os.environ.get(
    "SESSION_SECRET", "development-only-change-this-session-secret"
)
CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
GROUP_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
MODEL_NAME_PATTERN = re.compile(r"[^/\\]+\.glb\Z", re.IGNORECASE)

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
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


class SignupRequest(LoginRequest):
    confirm_password: str = Field(min_length=1, max_length=1024)


class User(BaseModel):
    username: str
    usergroup: str


def read_users() -> dict[str, tuple[str, str]]:
    users: dict[str, tuple[str, str]] = {}
    try:
        with USERS_FILE.open("r", encoding="utf-8", newline="") as file:
            for row in csv.reader(file):
                if not row or (len(row) == 1 and not row[0].strip()):
                    continue
                if len(row) not in (2, 3):
                    raise HTTPException(
                        status_code=500,
                        detail="The .users file contains a row with an invalid format.",
                    )
                username, usergroup = (value.strip() for value in row[:2])
                password_hash = row[2].strip() if len(row) == 3 else ""
                if username == "username" and usergroup == "usergroup":
                    continue
                if not username or not GROUP_PATTERN.fullmatch(usergroup):
                    raise HTTPException(
                        status_code=500,
                        detail="The .users file contains an invalid username or usergroup.",
                    )
                if username in users:
                    raise HTTPException(
                        status_code=500,
                        detail="The .users file contains a duplicate username.",
                    )
                users[username] = (usergroup, password_hash)
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=503,
            detail="No .users file is configured. Create one in the project root.",
        ) from error
    except (OSError, UnicodeError, csv.Error) as error:
        logger.exception("Could not read the configured users file")
        raise HTTPException(status_code=500, detail="Could not read the .users file.") from error
    return users


def write_users(users: dict[str, tuple[str, str]]) -> None:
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
            for username, (usergroup, password_hash) in users.items():
                row = [username, usergroup]
                if password_hash:
                    row.append(password_hash)
                writer.writerow(row)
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
    return User(username=username, usergroup=user[0])


CurrentUser = Annotated[User, Depends(authenticated_user)]


def optional_authenticated_user(request: Request) -> User | None:
    username = request.session.get("username")
    if not isinstance(username, str):
        return None
    user = read_users().get(username)
    if user is None:
        request.session.clear()
        return None
    return User(username=username, usergroup=user[0])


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


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/auth/login")
def login(credentials: LoginRequest, request: Request) -> User:
    account = read_users().get(credentials.username)
    if account is None or not verify_password(credentials.password, account[1]):
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    request.session.clear()
    request.session["username"] = credentials.username
    return User(username=credentials.username, usergroup=account[0])


@app.post("/api/auth/signup")
def signup(credentials: SignupRequest, request: Request) -> User:
    users = read_users()
    account = users.get(credentials.username)
    if account is None:
        raise HTTPException(status_code=401, detail="This username is not provisioned.")
    if account[1]:
        raise HTTPException(status_code=409, detail="This username already has a password.")
    if credentials.password != credentials.confirm_password:
        raise HTTPException(status_code=422, detail="Passwords do not match.")

    users[credentials.username] = (account[0], hash_password(credentials.password))
    write_users(users)

    request.session.clear()
    request.session["username"] = credentials.username
    return User(username=credentials.username, usergroup=account[0])


@app.get("/api/auth/me")
def me(user: CurrentUser) -> User:
    return user


@app.post("/api/auth/logout")
def logout(request: Request) -> Response:
    request.session.clear()
    return Response(status_code=204)


@app.get("/api/models")
def list_models(user: OptionalCurrentUser) -> list[dict[str, str]]:
    group_dir = model_group_directory(user.usergroup if user else "demo")
    try:
        files = [
            {"name": file.name}
            for file in group_dir.iterdir()
            if file.suffix.lower() == ".glb"
            and resolve_model_reference(file) is not None
        ]
    except OSError as error:
        logger.exception("Could not list models for group %s", user.usergroup)
        raise HTTPException(status_code=500, detail="Could not list the model library.") from error
    return sorted(files, key=lambda model: model["name"].casefold())


@app.get("/api/models/{filename}")
def get_model(filename: str, user: OptionalCurrentUser) -> FileResponse:
    if not MODEL_NAME_PATTERN.fullmatch(filename):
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

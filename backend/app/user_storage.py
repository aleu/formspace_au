import json
import re
from dataclasses import dataclass
from typing import Literal, TextIO

UserRole = Literal["admin", "viewer"]
GROUP_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")


@dataclass(frozen=True)
class AccountRecord:
    role: UserRole
    usergroup: str
    password_hash: str


def _add_user(
    users: dict[str, AccountRecord],
    username: str,
    role_value: str,
    usergroup: str,
    password_hash: str,
) -> None:
    if role_value not in ("admin", "viewer"):
        raise ValueError("The .users file contains an invalid role.")
    if (
        not username
        or not USERNAME_PATTERN.fullmatch(username)
        or (usergroup and not GROUP_PATTERN.fullmatch(usergroup))
    ):
        raise ValueError("The .users file contains an invalid username or usergroup.")
    if username in users:
        raise ValueError("The .users file contains a duplicate username.")
    role: UserRole = "admin" if role_value == "admin" else "viewer"
    users[username] = AccountRecord(role, usergroup, password_hash)


def parse_users_document(document: object) -> dict[str, AccountRecord]:
    if (
        not isinstance(document, dict)
        or set(document) != {"version", "users"}
        or type(document["version"]) is not int
        or document["version"] != 1
        or not isinstance(document["users"], list)
    ):
        raise ValueError("The .users file must be a version 1 JSON document.")

    users: dict[str, AccountRecord] = {}
    for record in document["users"]:
        if (
            not isinstance(record, dict)
            or set(record) != {"username", "role", "usergroup", "password_hash"}
            or not all(
                isinstance(record[field], str)
                for field in ("username", "role", "usergroup", "password_hash")
            )
        ):
            raise ValueError("The .users file contains a record with an invalid format.")
        _add_user(
            users,
            record["username"],
            record["role"],
            record["usergroup"],
            record["password_hash"],
        )
    return users


def users_document(users: dict[str, AccountRecord]) -> dict[str, object]:
    return {
        "version": 1,
        "users": [
            {
                "username": username,
                "role": account.role,
                "usergroup": account.usergroup,
                "password_hash": account.password_hash,
            }
            for username, account in users.items()
        ],
    }


def write_users_document(file: TextIO, users: dict[str, AccountRecord]) -> None:
    json.dump(users_document(users), file, indent=2)
    file.write("\n")

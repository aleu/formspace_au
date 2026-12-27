import json
import re
from typing import TextIO

from app.user_storage import GROUP_PATTERN

MODEL_FILENAME_PATTERN = re.compile(r"[^/\\]+\.glb\Z", re.IGNORECASE)


def parse_groups_document(document: object) -> dict[str, list[str]]:
    if (
        not isinstance(document, dict)
        or set(document) != {"version", "groups"}
        or type(document["version"]) is not int
        or document["version"] != 1
        or not isinstance(document["groups"], list)
    ):
        raise ValueError("The .groups file must be a version 1 JSON document.")

    groups: dict[str, list[str]] = {}
    for record in document["groups"]:
        if (
            not isinstance(record, dict)
            or set(record) != {"name", "models"}
            or not isinstance(record["name"], str)
            or not isinstance(record["models"], list)
            or not all(isinstance(filename, str) for filename in record["models"])
        ):
            raise ValueError("The .groups file contains a record with an invalid format.")

        name = record["name"]
        filenames = record["models"]
        if not GROUP_PATTERN.fullmatch(name):
            raise ValueError("The .groups file contains an invalid group name.")
        if name in groups:
            raise ValueError("The .groups file contains a duplicate group.")
        if any(not MODEL_FILENAME_PATTERN.fullmatch(filename) for filename in filenames):
            raise ValueError("The .groups file contains an invalid model filename.")
        if len(filenames) != len(set(filenames)):
            raise ValueError("The .groups file contains a duplicate model in a group.")
        groups[name] = filenames

    return groups


def groups_document(groups: dict[str, list[str]]) -> dict[str, object]:
    return {
        "version": 1,
        "groups": [
            {"name": name, "models": filenames}
            for name, filenames in groups.items()
        ],
    }


def write_groups_document(file: TextIO, groups: dict[str, list[str]]) -> None:
    json.dump(groups_document(groups), file, indent=2)
    file.write("\n")

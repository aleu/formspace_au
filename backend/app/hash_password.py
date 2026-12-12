import getpass

from app.security import hash_password


def main() -> None:
    password = getpass.getpass("Password to hash: ")
    if not password:
        raise SystemExit("Password must not be empty.")
    print(hash_password(password))


if __name__ == "__main__":
    main()

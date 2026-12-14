import argparse
import sys
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.auth.service import create_user, is_duplicate_error
from app.db import sessions
from app.models import ActorKind, Role
from app.repositories import audit
from app.schemas import Registration
from app.security import hash_password


def provision_admin(data: Registration) -> None:
    encoded = hash_password(data.password.get_secret_value())
    with sessions().begin() as db:
        user = create_user(db, data, encoded, Role.ADMIN)
        audit(db, "ADMIN_CREATED", None, actor_kind=ActorKind.CLI, target=user)


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="operation", required=True)
    create = commands.add_parser("create-admin")
    create.add_argument("--email", required=True)
    create.add_argument("--display-name", required=True)
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Run the CLI with an interactive terminal")
    password = getpass("Mật khẩu ADMIN: ")
    if password != getpass("Nhập lại mật khẩu: "):
        parser.error("Hai mật khẩu không khớp")
    try:
        provision_admin(
            Registration(email=args.email, display_name=args.display_name, password=password)
        )
    except ValidationError:
        parser.error("Email, tên hiển thị hoặc mật khẩu không hợp lệ")
    except IntegrityError as exc:
        if not is_duplicate_error(exc):
            raise
        parser.error("Email đã được sử dụng")
    print("Đã tạo tài khoản ADMIN.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

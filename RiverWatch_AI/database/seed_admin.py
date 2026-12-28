"""CLI helper to apply database/schema.sql and seed the initial Administrator."""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

import pymysql
from argon2 import PasswordHasher

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import Config  # noqa: E402


def apply_schema(host: str, port: int, user: str, password: str, schema_path: Path) -> None:
    """Execute SQL statements in schema.sql against MySQL."""
    sql_text = schema_path.read_text(encoding="utf-8")
    conn = pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        with conn.cursor() as cursor:
            for statement in [s.strip() for s in sql_text.split(";") if s.strip()]:
                cursor.execute(statement)
    finally:
        conn.close()


def seed_admin(
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    employee_id: str,
    full_name: str,
    email: str,
    department: str,
    admin_password: str,
) -> None:
    """Insert an initial Administrator account if email/employee_id does not exist."""
    hasher = PasswordHasher()
    pw_hash = hasher.hash(admin_password)

    conn = pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        charset="utf8mb4",
        autocommit=False,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT user_id FROM Users WHERE email = %s OR employee_id = %s",
                (email, employee_id),
            )
            if cursor.fetchone():
                print(f"Administrator '{email}' / '{employee_id}' already exists. Skipping.")
                return
            cursor.execute(
                """
                INSERT INTO Users (
                    employee_id, full_name, email, password_hash,
                    department, role, account_status
                ) VALUES (%s, %s, %s, %s, %s, 'Administrator', 'Active')
                """,
                (employee_id, full_name, email, pw_hash, department),
            )
            user_id = cursor.lastrowid
            cursor.execute(
                "INSERT INTO Activity_Logs (user_id, action) VALUES (%s, %s)",
                (user_id, "Initial Administrator account provisioned via CLI"),
            )
        conn.commit()
        print(f"Created Administrator account '{email}' (ID: {employee_id}).")
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply RiverWatch AI MySQL schema and seed Admin.")
    parser.add_argument("--mysql-user", default=Config.MYSQL_USER)
    parser.add_argument("--mysql-password", default=Config.MYSQL_PASSWORD)
    parser.add_argument("--mysql-host", default=Config.MYSQL_HOST)
    parser.add_argument("--mysql-port", type=int, default=Config.MYSQL_PORT)
    parser.add_argument("--mysql-db", default=Config.MYSQL_DB)
    parser.add_argument("--employee-id", default="ADM-001")
    parser.add_argument("--full-name", default="System Administrator")
    parser.add_argument("--email", required=True)
    parser.add_argument("--department", default="Disaster Management & GIS Operations")
    parser.add_argument("--admin-password", default=None)
    args = parser.parse_args()

    mysql_pw = args.mysql_password or getpass.getpass(f"MySQL password for {args.mysql_user}: ")
    admin_pw = args.admin_password or getpass.getpass("Initial Administrator password (min 10 chars): ")
    if len(admin_pw) < 10:
        raise SystemExit("Error: Administrator password must be at least 10 characters.")

    schema_file = ROOT_DIR / "database" / "schema.sql"
    apply_schema(args.mysql_host, args.mysql_port, args.mysql_user, mysql_pw, schema_file)
    seed_admin(
        host=args.mysql_host,
        port=args.mysql_port,
        user=args.mysql_user,
        password=mysql_pw,
        database=args.mysql_db,
        employee_id=args.employee_id,
        full_name=args.full_name,
        email=args.email,
        department=args.department,
        admin_password=admin_pw,
    )


if __name__ == "__main__":
    main()

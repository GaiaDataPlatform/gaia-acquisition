#!/usr/bin/env python3
"""Create the first admin user.  docker exec -it gaia-acq-api python create_admin.py"""
import asyncio
import getpass
import os
import sys
import uuid

import aiosqlite
import bcrypt


async def main():
    db_path = os.environ.get("SQLITE_PATH", "/data/gaia.db")

    print("=== Gaia Acquisition — Create Admin User ===\n")
    username     = input("Username: ").strip()
    display_name = input("Display name: ").strip()
    email        = input("Email (optional, press Enter to skip): ").strip() or None

    while True:
        password = getpass.getpass("Password: ")
        confirm  = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("Passwords do not match.")
            continue
        if len(password) < 8:
            print("Minimum 8 characters.")
            continue
        break

    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    user_id = str(uuid.uuid4())

    try:
        async with aiosqlite.connect(db_path) as conn:
            await conn.execute("PRAGMA journal_mode = WAL")
            await conn.execute(
                """
                INSERT INTO users (id, username, display_name, email, role, password_hash)
                VALUES (?, ?, ?, ?, 'admin', ?)
                ON CONFLICT(username) DO UPDATE
                  SET display_name=excluded.display_name,
                      email=excluded.email,
                      role='admin',
                      password_hash=excluded.password_hash,
                      is_active=1
                """,
                (user_id, username, display_name, email, pw_hash),
            )
            await conn.commit()
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"\nAdmin '{username}' created/updated. Login: http://<VM-IP>:8080/login")


if __name__ == "__main__":
    asyncio.run(main())

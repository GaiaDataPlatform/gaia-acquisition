#!/usr/bin/env python3
"""Create the first admin user.  docker exec -it gaia-acq-api python create_admin.py"""
import asyncio
import getpass
import os
import sys
import asyncpg
import bcrypt


async def main():
    dsn = os.environ.get("POSTGRES_DSN", "").replace("postgresql+asyncpg://", "postgresql://")
    if not dsn:
        print("ERROR: POSTGRES_DSN not set.", file=sys.stderr); sys.exit(1)

    print("=== Gaia Acquisition — Create Admin User ===\n")
    username     = input("Username: ").strip()
    display_name = input("Display name: ").strip()
    email        = input("Email (optional, press Enter to skip): ").strip() or None

    while True:
        password = getpass.getpass("Password: ")
        confirm  = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("Passwords do not match."); continue
        if len(password) < 8:
            print("Minimum 8 characters."); continue
        break

    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    try:
        conn = await asyncpg.connect(dsn=dsn)
        await conn.execute(
            """INSERT INTO gaia.users (username, display_name, email, role, password_hash)
               VALUES ($1, $2, $3, 'admin', $4)
               ON CONFLICT (username) DO UPDATE
                 SET display_name=$2, email=$3, role='admin', password_hash=$4, is_active=TRUE""",
            username, display_name, email, pw_hash)
        await conn.close()
    except Exception as e:
        print(f"\nERROR: {e}", file=sys.stderr); sys.exit(1)

    print(f"\nAdmin '{username}' created. Login: http://<VM-IP>:8080/login")


if __name__ == "__main__":
    asyncio.run(main())

r"""Set a NekoBooru account's password locally. From the repo root:

    venv\Scripts\python.exe scripts\set-password.py     (Windows)
    venv/bin/python scripts/set-password.py             (Linux/macOS)

Finds the database as the server does: NEKO_DATA_DIR, else the folder chosen in
Settings, else data/. Ends every session and API token of the account. Prompts for the password - it is never echoed, never passed as an argument,
and so never lands in shell history.
"""
import getpass
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.accounts import MIN_PASSWORD_LENGTH, hash_password  # noqa: E402
from app.core import settings  # noqa: E402

db_path = settings.database_path
if not db_path.exists():
    sys.exit(f"No database at {db_path}")

conn = sqlite3.connect(db_path)
users = conn.execute("SELECT id, username, is_admin FROM users ORDER BY id").fetchall()
if not users:
    sys.exit("No users exist yet - create the admin account in the web UI instead.")

print("Accounts:")
for uid, name, admin in users:
    print(f"  [{uid}] {name}{'  (admin)' if admin else ''}")

if len(users) == 1:
    target = users[0]
    print(f"\nSetting the password for '{target[1]}'.")
else:
    wanted = input("\nAccount id to change: ").strip()
    match = [u for u in users if str(u[0]) == wanted]
    if not match:
        sys.exit("No account with that id.")
    target = match[0]

pw = getpass.getpass(f"New password (min {MIN_PASSWORD_LENGTH} chars, not echoed): ")
if len(pw) < MIN_PASSWORD_LENGTH:
    sys.exit(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
if pw != getpass.getpass("Confirm password: "):
    sys.exit("Passwords did not match - nothing changed.")

conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(pw), target[0]))
sessions, tokens = (
    conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (target[0],)).rowcount for table in ("sessions", "api_tokens")
)
conn.commit()
conn.close()

print(f"\nPassword updated for '{target[1]}'. Ended {sessions} session(s) and {tokens} API token(s).")
print("Sign in again with the new password, in the browser extension and the phone app too.")

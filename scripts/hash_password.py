"""Make a password hash for the app's sign-in.  Usage: python scripts/hash_password.py [username]

Prints the line to paste under [auth.users] in the app's Secrets (Streamlit Cloud: App > Settings > Secrets,
locally .streamlit/secrets.toml). The password is typed without echo and is never stored anywhere.
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from auth import hash_password  # noqa: E402

user = (sys.argv[1] if len(sys.argv) > 1 else input("Username: ")).strip().lower()
pw = getpass.getpass("Password (not shown): ")
if len(pw) < 12:
    sys.exit("Use at least 12 characters.")
if pw != getpass.getpass("Again: "):
    sys.exit("The two passwords differ.")
print("\n[auth.users]")
print(f'{user} = "{hash_password(pw)}"')

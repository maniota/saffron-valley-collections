"""Sign-in for the app.

Users live in Streamlit secrets (on Streamlit Cloud: App > Settings > Secrets; locally: .streamlit/secrets.toml,
which is gitignored), never in the repo, and only as salted PBKDF2 hashes:

    [auth.users]
    reviewer = "pbkdf2_sha256$600000$<salt hex>$<hash hex>"

Make a hash with:  python scripts/hash_password.py
If no users are configured the app stays locked (fail closed). Nothing is read from Drive until someone signs in.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

ITERATIONS = 600_000  # OWASP 2023 guidance for PBKDF2-HMAC-SHA256
MAX_TRIES = 5          # per browser session, then a cool-down
COOL_DOWN = 60         # seconds


def hash_password(password: str, salt: bytes | None = None, iterations: int = ITERATIONS) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify(password: str, stored: str) -> bool:
    """Constant-time check of a password against a stored hash. Malformed hashes never verify."""
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256" or int(iters) < 100_000:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, AttributeError, TypeError):
        return False


# A dummy hash so an unknown username takes as long as a wrong password (no username probing by timing).
_DUMMY = hash_password(secrets.token_hex(8))


def check(users: dict, username: str, password: str) -> bool:
    stored = users.get((username or "").strip().lower())
    # spaces or a line break picked up when copying the password are ignored (the passwords never contain them)
    ok = verify((password or "").strip(), stored or _DUMMY)
    return bool(stored) and ok


def configured_users(st) -> dict:
    try:
        users = st.secrets.get("auth", {}).get("users", {})
        return {str(k).strip().lower(): str(v) for k, v in dict(users).items()}
    except Exception:  # no secrets file at all
        return {}


def gate(st, ui) -> str:
    """Show the sign-in screen until a valid user signs in; returns the username. Stops the script otherwise."""
    if st.session_state.get("auth_user"):
        st.empty()  # same element layout as the sign-in run, so the tabs aren't rebuilt (and reset) on the next click
        return st.session_state.auth_user
    users = configured_users(st)
    # The whole sign-in screen (its styling included) lives in one placeholder. On success it's cleared at once and
    # the app carries on in the same run: no rerun, so no leftover sign-in fields linger while the app draws.
    slot = st.empty()
    signed_in = None
    with slot.container():
        ui.login_screen_css()
        _, mid, _ = st.columns([1, 1.15, 1])
        with mid:
            ui.login_header()
            if not users:
                st.error("Sign-in isn't set up yet, so the app stays locked. Add a user under [auth.users] in the "
                         "app's Secrets (see auth.py).")
                st.stop()
            wait = st.session_state.get("auth_locked_until", 0) - time.time()
            with st.form("login", border=False):
                username = st.text_input("Username", autocomplete="username")
                password = st.text_input("Password", type="password", autocomplete="current-password")
                submitted = st.form_submit_button("Sign in", type="primary", width="stretch", disabled=wait > 0)
            if wait > 0:
                st.warning(f"Too many attempts. Try again in {int(wait) + 1} seconds.")
            elif submitted and check(users, username, password):
                signed_in = username.strip().lower()
            elif submitted:
                fails = st.session_state.get("auth_fails", 0) + 1
                st.session_state.auth_fails = fails
                if fails >= MAX_TRIES:
                    st.session_state.auth_locked_until = time.time() + COOL_DOWN
                    st.session_state.auth_fails = 0
                st.error("That username and password don't match.")
            ui.login_footer()
    if signed_in:
        slot.empty()
        st.session_state.auth_user = signed_in
        st.session_state.pop("auth_fails", None)
        return signed_in
    st.stop()

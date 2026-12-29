"""Accounts, invite codes and sign in. Secrets are only ever stored as slow hashes."""
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import db

ROLES = ("worker", "clinic", "employer", "admin")
STAY = {"worker": 30 * 24, "clinic": 12, "employer": 12, "admin": 2}  # hours signed in
USERNAME = re.compile(r"[\w.]{3,30}")  # letters of any language, digits, _ and .
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # nothing that looks like something else
FREE_TRIES, GUEST_DAYS, INVITE_DAYS = 5, 3, 14


class AuthError(Exception):
    """code is a short word the page turns into a sentence."""

    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def utc():
    return datetime.now(timezone.utc)


def practice():
    return (os.environ.get("PRACTICE") or "1").strip() == "1"  # on unless it is switched off, so a missing line never leaves an empty app


# Hashes

def slow_hash(secret, salt=None):
    salt = salt or secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(secret.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()}"


def matches(secret, stored):
    return hmac.compare_digest(slow_hash(secret, bytes.fromhex(stored.split("$")[0])), stored)


def fast_hash(value):
    """For long random values only (session cookies and invite codes)."""
    return hashlib.sha256(value.encode()).hexdigest()


_NOBODY = slow_hash("nobody")

# Slowing down guesses. Accounts are locked in the database; addresses are counted in memory.
_recent, _recent_lock = defaultdict(deque), threading.Lock()


def slow_down(kind, address, most, minutes=10):
    now = time.monotonic()
    with _recent_lock:
        if len(_recent) > 5000:
            _recent.clear()
        seen = _recent[(kind, address)]
        while seen and seen[0] < now - minutes * 60:
            seen.popleft()
        if len(seen) >= most:
            raise AuthError("locked", 429)
        seen.append(now)


def _lock_minutes(fails):
    """No wait for the first tries, then 1, 2, 4 ... up to 60 minutes."""
    return 0 if fails < FREE_TRIES else min(60, 2 ** (fails - FREE_TRIES))


# Accounts

def check_secret(role, secret):
    if role == "worker":
        if not re.fullmatch(r"[0-9]{6}", secret) or secret in "0123456789 9876543210" or len(set(secret)) == 1:
            raise AuthError("weak_pin")
    elif len(secret) < 10:
        raise AuthError("weak_password")


def join(role, username, secret, name="", invite=None):
    username = username.strip()
    if not USERNAME.fullmatch(username) or username.casefold() == "admin":
        raise AuthError("bad_username")
    check_secret(role, secret)
    stored = slow_hash(secret)
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        clinic_id = None
        if role != "worker":
            row = c.execute("SELECT * FROM invites WHERE code = ? AND role = ? AND used = 0 AND expires > ?",
                            (fast_hash(clean_code(invite)), role, utc().isoformat())).fetchone()
            if not row:
                raise AuthError("bad_invite", 403)
            clinic_id = row["clinic_id"]
        if c.execute("SELECT 1 FROM accounts WHERE username = ?", (username.casefold(),)).fetchone():
            raise AuthError("taken", 409)
        if role != "worker":
            c.execute("UPDATE invites SET used = 1 WHERE id = ?", (row["id"],))
        account_id = c.execute("INSERT INTO accounts (role, username, secret, name, clinic_id, created) VALUES (?, ?, ?, ?, ?, ?)",
                               (role, username.casefold(), stored, name.strip(), clinic_id, utc().isoformat())).lastrowid
    return open_session(account_id, role)


def guest():
    """Practice mode only: a throwaway worker who also sees the clinic desk for their own requests."""
    if not practice():
        raise AuthError("not_allowed", 403)
    with db.connect() as c:
        old = [r["id"] for r in c.execute("SELECT id FROM accounts WHERE guest = 1 AND created < ?",
                                          ((utc() - timedelta(days=GUEST_DAYS)).isoformat(),))]
        account_id = c.execute("INSERT INTO accounts (role, username, secret, guest, auto, created) VALUES ('worker', ?, '', 1, 1, ?)",
                               (f"guest {secrets.token_hex(8)}", utc().isoformat())).lastrowid
    for expired in old:
        remove(expired)
    return open_session(account_id, "worker")


def sign_in(role, username, secret):
    if role == "admin":
        return _admin_sign_in(secret)
    with db.connect() as c:
        row = c.execute("SELECT * FROM accounts WHERE username = ? AND role = ? AND guest = 0",
                        (username.strip().casefold(), role)).fetchone()
    if not row:
        matches(secret, _NOBODY)  # takes as long as a real check, so names cannot be discovered
        raise AuthError("bad_login", 401)
    _try(row["id"], lambda: matches(secret, row["secret"]))
    return open_session(row["id"], role)


def _try(account_id, check):
    with db.connect() as c:
        row = c.execute("SELECT fails, locked_until FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row["locked_until"] and row["locked_until"] > utc().isoformat():
            raise AuthError("locked", 429)
        # Counted before checking, so many tries at the same moment cannot slip through.
        c.execute("UPDATE accounts SET fails = fails + 1, locked_until = ? WHERE id = ?",
                  ((utc() + timedelta(minutes=_lock_minutes(row["fails"] + 1))).isoformat(), account_id))
    if not check():
        raise AuthError("bad_login", 401)
    with db.connect() as c:
        c.execute("UPDATE accounts SET fails = 0, locked_until = NULL WHERE id = ?", (account_id,))


def _admin_sign_in(secret):
    wanted = os.environ.get("ADMIN_PASSWORD") or ""
    if len(wanted) < 10:
        raise AuthError("no_admin", 403)
    with db.connect() as c:
        c.execute("INSERT OR IGNORE INTO accounts (role, username, secret, created) VALUES ('admin', 'admin', '', ?)", (utc().isoformat(),))
        account_id = c.execute("SELECT id FROM accounts WHERE username = 'admin'").fetchone()["id"]
    _try(account_id, lambda: hmac.compare_digest(secret.encode(), wanted.encode()))
    return open_session(account_id, "admin")


def remove(account_id):
    """The account, every case and everything saved with them."""
    for case_id in db.cases_of(account_id):
        db.delete_case(case_id)
    with db.connect() as c:
        for table, column in (("sessions", "account_id"), ("usage", "who"), ("accounts", "id")):
            c.execute(f"DELETE FROM {table} WHERE {column} = ?", (account_id,))


# Sessions

def open_session(account_id, role):
    token = secrets.token_urlsafe(32)
    with db.connect() as c:
        c.execute("DELETE FROM sessions WHERE expires < ?", (utc().isoformat(),))
        c.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                  (fast_hash(token), account_id, (utc() + timedelta(hours=STAY[role])).isoformat()))
    return token


def who(token, role):
    """The account behind this cookie, if it is still signed in with this role."""
    if not token:
        return None
    with db.connect() as c:
        row = c.execute("SELECT a.* FROM sessions s JOIN accounts a ON a.id = s.account_id WHERE s.token = ? AND s.expires > ? AND a.role = ?",
                        (fast_hash(token), utc().isoformat(), role)).fetchone()
    if not row or (row["guest"] and not practice()):
        return None
    return {k: row[k] for k in ("id", "role", "username", "name", "clinic_id", "guest", "auto")}


def sign_out(token):
    with db.connect() as c:
        c.execute("DELETE FROM sessions WHERE token = ?", (fast_hash(token or ""),))


# Invite codes

def clean_code(code):
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def invite(role, clinic_id=None):
    if role not in ("clinic", "employer"):
        raise AuthError("not_allowed")
    code = "".join(secrets.choice(LETTERS) for _ in range(10))
    with db.connect() as c:
        c.execute("INSERT INTO invites (code, role, clinic_id, expires) VALUES (?, ?, ?, ?)",
                  (fast_hash(code), role, clinic_id, (utc() + timedelta(days=INVITE_DAYS)).isoformat()))
    return f"{code[:5]} {code[5:]}"

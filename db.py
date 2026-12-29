"""SQLite tables and queries. WUSUL_DB names the file; Practice mode has its own by default."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS offers (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER, status TEXT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER, tool TEXT, result TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS trace (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER, at TEXT, who TEXT, kind TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS monthly_totals (month TEXT PRIMARY KEY, completed_visits INTEGER, workers_covered INTEGER);
CREATE TABLE IF NOT EXISTS accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, username TEXT NOT NULL UNIQUE,
  secret TEXT NOT NULL, name TEXT DEFAULT '', clinic_id TEXT, guest INTEGER DEFAULT 0, auto INTEGER DEFAULT 0,
  fails INTEGER DEFAULT 0, locked_until TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, account_id INTEGER NOT NULL, expires TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS invites (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, role TEXT, clinic_id TEXT,
  used INTEGER DEFAULT 0, expires TEXT);
CREATE TABLE IF NOT EXISTS clinics (id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage (day TEXT, what TEXT, who INTEGER, n INTEGER, PRIMARY KEY (day, what, who));
"""

CASE_DEFAULTS = {
    "token": "", "name": "", "language": "en", "consent": False, "status": "open",
    "plan_name": None, "network": None, "copay": None, "expiry": None,
    "shift_start": None, "shift_end": None,
    "refusals": [], "shown_offer_id": None, "approved_offer_id": None, "booked_offer_id": None,
    "escalated": False, "escalation_reason": None,
    "visit_pack": None, "leave_request": None, "med_schedule": None,
    "account_id": None, "visit_kind": "general", "gp_first": False, "no_clinics": False, "opened": None,
    "requests": 0, "followup": None, "card_pending": None, "rx_pending": None, "rx": None,
    "stop": None, "corrected": 0,
}


def now():
    """UAE time (UTC+4), without a timezone attached."""
    return datetime.now(timezone(timedelta(hours=4))).replace(tzinfo=None)


def current_month():
    return now().strftime("%Y-%m")


SAMPLE_YEAR = (18, 21, 19, 26, 24, 31, 28, 35, 33, 38, 36, 41, 37)  # 12 finished months, then the running one


def last_months(count):
    """The last `count` months as "YYYY-MM", oldest first, ending with this one."""
    today = now()
    number = today.year * 12 + today.month - 1
    return [f"{n // 12}-{n % 12 + 1:02d}" for n in range(number - count + 1, number + 1)]


def finished_months(count=12):
    """The last `count` months that are over. The running month is never in here."""
    return last_months(count + 1)[:-1]


def practice():
    return (os.environ.get("PRACTICE") or "1").strip() == "1"  # on unless it is switched off, so a missing line never leaves an empty app


@contextmanager
def connect():
    conn = sqlite3.connect(os.environ.get("WUSUL_DB") or ("practice.db" if practice() else "wusul.db"), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA secure_delete = ON")  # deleted data is overwritten
        conn.executescript(SCHEMA)
        if practice():  # labelled as sample data on the employer page, and never present in the normal app
            conn.executemany("INSERT OR IGNORE INTO monthly_totals VALUES (?, ?, 180)", zip(last_months(13), SAMPLE_YEAR))
        conn.commit()
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with connect():
        pass


# Cases

def create_case(**fields):
    data = {**CASE_DEFAULTS, "opened": now().isoformat(timespec="minutes"), **fields}
    with connect() as c:
        case_id = c.execute("INSERT INTO cases (data) VALUES (?)", (json.dumps(data),)).lastrowid
    return {**data, "id": case_id}


def get_case(case_id):
    with connect() as c:
        row = c.execute("SELECT data FROM cases WHERE id = ?", (case_id,)).fetchone()
    return {**json.loads(row["data"]), "id": int(case_id)} if row else None


def snapshot(case_id):
    """(case, messages, offers, activity) from one single moment, or None.
    Read one by one, the agent could write in between, and the page would wait for news it already has."""
    with connect() as c:
        c.execute("BEGIN")
        row = c.execute("SELECT data FROM cases WHERE id = ?", (case_id,)).fetchone()
        if not row:
            return None
        messages, offers, activity = (c.execute(f"SELECT * FROM {table} WHERE case_id = ? ORDER BY id", (case_id,)).fetchall()
                                      for table in ("messages", "offers", "activity"))
    return ({**json.loads(row["data"]), "id": int(case_id)}, [{"id": m["id"], **json.loads(m["data"])} for m in messages],
            [_offer(o) for o in offers], [{k: a[k] for k in ("id", "tool", "result", "at")} for a in activity])


def find_case(token):
    """The case with this unguessable token (used in worker URLs), or None."""
    with connect() as c:
        row = c.execute("SELECT id FROM cases WHERE json_extract(data, '$.token') = ?", (token,)).fetchone()
    return get_case(row["id"]) if token and row else None


def cases_of(account_id):
    """Case ids of one account, newest first."""
    with connect() as c:
        rows = c.execute("SELECT id FROM cases WHERE json_extract(data, '$.account_id') = ? ORDER BY id DESC", (account_id,))
        return [r["id"] for r in rows.fetchall()]


def is_guest(account_id):
    with connect() as c:
        row = c.execute("SELECT guest FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return bool(row and row["guest"])


def auto_on(account_id):
    with connect() as c:
        row = c.execute("SELECT auto FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return bool(row and row["auto"])


def set_auto(account_id, on):
    with connect() as c:
        c.execute("UPDATE accounts SET auto = ? WHERE id = ?", (int(on), account_id))


def escalated_cases():
    """For the admin: only the number, the time and the kind of reason."""
    with connect() as c:
        rows = c.execute("SELECT id, json_extract(data, '$.escalated_at') AS at, json_extract(data, '$.escalation_reason') AS reason "
                         "FROM cases WHERE json_extract(data, '$.escalated') ORDER BY id DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]


# Clinics added by the admin

def add_clinic(clinic):
    with connect() as c:
        return c.execute("INSERT INTO clinics (data) VALUES (?)", (json.dumps(clinic),)).lastrowid


def list_clinics():
    with connect() as c:
        rows = c.execute("SELECT id, data FROM clinics ORDER BY id").fetchall()
    return [{**json.loads(r["data"]), "id": f"a{r['id']}"} for r in rows]


def remove_clinic(clinic_id):
    with connect() as c:
        return c.execute("DELETE FROM clinics WHERE id = ?", (int(clinic_id[1:]),)).rowcount == 1


# Daily use, so one person or one bad day cannot run up the bill

def count_use(what, who=0):
    with connect() as c:
        c.execute("INSERT INTO usage VALUES (?1, ?2, ?3, 1) ON CONFLICT (day, what, who) DO UPDATE SET n = n + 1",
                  (now().date().isoformat(), what, who))


def used_today(what, who=0):
    with connect() as c:
        row = c.execute("SELECT n FROM usage WHERE day = ? AND what = ? AND who = ?", (now().date().isoformat(), what, who)).fetchone()
    return row["n"] if row else 0


def update_case(case_id, **fields):
    fields.pop("id", None)
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT data FROM cases WHERE id = ?", (case_id,)).fetchone()
        if not row:
            raise KeyError(f"No case {case_id}")
        data = {**json.loads(row["data"]), **fields}
        c.execute("UPDATE cases SET data = ? WHERE id = ?", (json.dumps(data), case_id))
    return {**data, "id": int(case_id)}


def delete_case(case_id):
    """Remove the case and every row that belongs to it. Monthly totals stay."""
    with connect() as c:
        for table in ("messages", "offers", "activity", "trace"):
            c.execute(f"DELETE FROM {table} WHERE case_id = ?", (case_id,))
        c.execute("DELETE FROM cases WHERE id = ?", (case_id,))


# Messages (content may be text or a list of Claude content blocks)

def add_message(case_id, role, content):
    data = json.dumps({"role": role, "content": content})
    with connect() as c:
        return c.execute("INSERT INTO messages (case_id, data) SELECT ?1, ?2 WHERE EXISTS "
                         "(SELECT 1 FROM cases WHERE id = ?1)", (case_id, data)).lastrowid


def list_messages(case_id):
    with connect() as c:
        rows = c.execute("SELECT id, data FROM messages WHERE case_id = ? ORDER BY id", (case_id,)).fetchall()
    return [{"id": r["id"], **json.loads(r["data"])} for r in rows]


# Offers

def _offer(row):
    return {**json.loads(row["data"]), "id": row["id"], "case_id": row["case_id"], "status": row["status"]}


def save_offer(case_id, offer, status="found"):
    data = {k: v for k, v in offer.items() if k not in ("id", "case_id", "status")}
    with connect() as c:
        offer_id = c.execute("INSERT INTO offers (case_id, status, data) VALUES (?, ?, ?)",
                             (case_id, status, json.dumps(data))).lastrowid
    return {**data, "id": offer_id, "case_id": int(case_id), "status": status}


def get_offer(offer_id):
    with connect() as c:
        row = c.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    return _offer(row) if row else None


def list_offers(case_id=None, status=None):
    """All offers, optionally for one case and/or one status (the clinic desk uses status='requested')."""
    with connect() as c:
        rows = c.execute("SELECT * FROM offers WHERE (?1 IS NULL OR case_id = ?1) AND (?2 IS NULL OR status = ?2) "
                         "ORDER BY id", (case_id, status)).fetchall()
    return [_offer(r) for r in rows]


def set_offer_status(offer_id, status, expected=None):
    """Change the status; with `expected`, only if it still has that status. True if changed."""
    with connect() as c:
        cur = c.execute("UPDATE offers SET status = ?1 WHERE id = ?2 AND (?3 IS NULL OR status = ?3)",
                        (status, offer_id, expected))
        return cur.rowcount == 1


# Activity panel

def log_activity(case_id, tool, result):
    with connect() as c:
        c.execute("INSERT INTO activity (case_id, tool, result, at) SELECT ?1, ?2, ?3, ?4 WHERE EXISTS "
                  "(SELECT 1 FROM cases WHERE id = ?1)",
                  (case_id, tool, str(result), now().isoformat(timespec="seconds")))


def list_activity(case_id):
    with connect() as c:
        rows = c.execute("SELECT id, tool, result, at FROM activity WHERE case_id = ? ORDER BY id", (case_id,))
        return [dict(r) for r in rows.fetchall()]


# Agent steps: who did what, for the worker's own screen

def trace(case_id, who, kind, **data):
    """who is ai, code, worker or clinic."""
    with connect() as c:
        c.execute("INSERT INTO trace (case_id, at, who, kind, data) SELECT ?1, ?2, ?3, ?4, ?5 WHERE EXISTS (SELECT 1 FROM cases WHERE id = ?1)",
                  (case_id, now().strftime("%H:%M:%S"), who, kind, json.dumps(data, ensure_ascii=False)))


def list_trace(case_id):
    with connect() as c:
        rows = c.execute("SELECT * FROM trace WHERE case_id = ? ORDER BY id", (case_id,)).fetchall()
    return [{"id": r["id"], "at": r["at"], "by": r["who"], "kind": r["kind"], "data": json.loads(r["data"])} for r in rows]


def copy_trace(old, new):
    with connect() as c:
        c.execute("INSERT INTO trace (case_id, at, who, kind, data) SELECT ?, at, who, kind, data FROM trace WHERE case_id = ? ORDER BY id", (new, old))


# Employer totals

def get_monthly_totals(month=None):
    month = month or finished_months(1)[0]
    with connect() as c:
        row = c.execute("SELECT * FROM monthly_totals WHERE month = ?", (month,)).fetchone()
    return dict(row) if row else {"month": month, "completed_visits": 0, "workers_covered": 0}


def complete_visit(case_id, count=True):
    """Close a booked case and count it, in one transaction. False if it was not booked.
    A practice guest's visit is not counted, so it never changes anyone's numbers."""
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        closed = c.execute("UPDATE cases SET data = json_set(data, '$.status', 'completed') WHERE id = ? "
                           "AND json_extract(data, '$.status') = 'booked' AND NOT json_extract(data, '$.escalated')",
                           (case_id,)).rowcount == 1
        if closed and count:
            _count_visit(c, current_month())
    return closed


def _count_visit(c, month):
    workers = 180 if practice() else c.execute("SELECT COUNT(*) FROM accounts WHERE role = 'worker'").fetchone()[0]
    c.execute("INSERT INTO monthly_totals VALUES (?1, 0, ?2) ON CONFLICT (month) DO UPDATE SET workers_covered = ?2", (month, workers))
    c.execute("UPDATE monthly_totals SET completed_visits = completed_visits + 1 WHERE month = ?", (month,))


def add_completed_visit(month=None):
    with connect() as c:
        _count_visit(c, month or current_month())

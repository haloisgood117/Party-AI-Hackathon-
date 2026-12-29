"""Remembers each patient's confirmed records, so the next check-in can follow up.

Nothing is remembered unless the page or the patient gives a patient number, and
only confirmed records are kept, for 30 days. The file stays on the server's computer
and Git ignores it.

If the file can't be read or written, the check-in carries on without a memory.

There is no sign-in, so anyone who types a patient's number could see their last record,
and short numbers are easy to guess. That is fine for made-up patients. It must be fixed before real ones use this.
"""
import json
import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

FILE = Path(os.environ.get("HISTORY_FILE") or Path(__file__).resolve().parents[1] / "data" / "history.db")
KEEP_DAYS = 30


def _open():
    FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(FILE)
    try:
        db.execute("CREATE TABLE IF NOT EXISTS checkins (patient TEXT, day TEXT, record TEXT)")
    except sqlite3.Error:
        db.close()
        raise
    return db


def save(patient, record):
    try:
        with closing(_open()) as db, db:
            db.execute("INSERT INTO checkins VALUES (?, ?, ?)", (patient, date.today().isoformat(), json.dumps(record)))
            db.execute("DELETE FROM checkins WHERE day < ?", (_oldest_day(),))
    except (sqlite3.Error, OSError) as error:
        print(f"History not saved: {type(error).__name__}")


def last(patient):
    """The patient's latest (day, record), or None."""
    try:
        with closing(_open()) as db:
            row = db.execute("SELECT day, record FROM checkins WHERE patient = ? AND day >= ? ORDER BY rowid DESC LIMIT 1",
                             (patient, _oldest_day())).fetchone()
        return (row[0], json.loads(row[1])) if row else None
    except (sqlite3.Error, OSError, ValueError) as error:
        print(f"History not read: {type(error).__name__}")
        return None


def _oldest_day():
    return (date.today() - timedelta(days=KEEP_DAYS)).isoformat()


def forget(patient):
    with closing(_open()) as db, db:
        db.execute("DELETE FROM checkins WHERE patient = ?", (patient,))

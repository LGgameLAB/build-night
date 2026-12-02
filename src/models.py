"""Data model + presets for the companion portal (V1).

Storing everything in SQLite so the app survives restarts.
"""
import sqlite3
from datetime import datetime

DB_PATH = "/tmp/companion_portal.db"

# -- Preset personalities ----------------------------------------------------
PERSONALITIES = [
    {
        "value": "warm_gentle",
        "label": "Warm & Gentle",
        "desc": "Speaks softly and patiently, using a calm, soothing tone.",
    },
    {
        "value": "encouraging",
        "label": "Encouraging",
        "desc": "Offers steady praise and gentle words of encouragement.",
    },
    {
        "value": "playful",
        "label": "Playful",
        "desc": "Uses light humor, songs, and fun activities to engage.",
    },
    {
        "value": "calm_soothing",
        "label": "Calm & Soothing",
        "desc": "Focuses on breathing, relaxation, and a slow, steady pace.",
    },
    {
        "value": "storyteller",
        "label": "Storyteller",
        "desc": "Shares memories and gentle stories to spark connection.",
    },
    {
        "value": "patient_steady",
        "label": "Patient & Steady",
        "desc": "Goes at a slow, unhurried pace with no rushing.",
    },
]

# -- All available traits (editable by the family) ---------------------------
ALL_TRAITS = [
    "patient", "kind", "encouraging", "calm", "cheerful", "gentle",
    "steady", "warm", "attentive", "reassuring", "empathetic", "playful",
]

# -- Reminder frequencies ----------------------------------------------------
FREQUENCY_OPTIONS = ["daily", "weekdays", "weekends", "weekly"]


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS companions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            personality TEXT NOT NULL,
            traits TEXT NOT NULL DEFAULT '',
            reminders TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            companion_id INTEGER NOT NULL,
            time TEXT NOT NULL,
            message TEXT NOT NULL,
            frequency TEXT NOT NULL DEFAULT 'daily',
            active INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (companion_id) REFERENCES companions(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_reminders_companion
            ON reminders(companion_id);
        """
    )
    db.commit()
    db.close()


def _row_to_companion(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "personality": row["personality"],
        "traits": [t for t in row["traits"].split(",") if t],
        "reminders": [r for r in row["reminders"].split("|") if r],
        "notes": row["notes"],
        "created_at": row["created_at"],
    }


def get_companion(id_):
    db = get_db()
    row = db.execute(
        "SELECT * FROM companions WHERE id = ?", (id_,)
    ).fetchone()
    db.close()
    if not row:
        return None
    companion = _row_to_companion(row)
    companion["reminders"] = _get_reminders(companion["id"])
    return companion


def list_companions():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM companions ORDER BY id DESC"
    ).fetchall()
    db.close()
    companions = []
    for row in rows:
        c = _row_to_companion(row)
        c["reminders"] = _get_reminders(c["id"])
        companions.append(c)
    return companions


def _get_reminders(companion_id):
    db = get_db()
    rows = db.execute(
        "SELECT id, time, message, frequency, active FROM reminders "
        "WHERE companion_id = ? ORDER BY time", (companion_id,)
    ).fetchall()
    db.close()
    return [{"id": r["id"], "time": r["time"], "message": r["message"],
             "frequency": r["frequency"], "active": bool(r["active"])}
            for r in rows]


def create_companion(form):
    db = get_db()
    db.execute(
        "INSERT INTO companions (name, personality, traits, reminders, notes) "
        "VALUES (?, ?, ?, '', ?)",
        (form["name"], form["personality"], form["traits"], form["notes"]),
    )
    db.commit()
    row = db.execute(
        "SELECT last_insert_rowid() AS id FROM companions"
    ).fetchone()
    db.close()
    cid = row["id"]
    for r in form.get("reminders", []):
        db = get_db()
        db.execute(
            "INSERT INTO reminders (companion_id, time, message, frequency, active) "
            "VALUES (?, ?, ?, ?, ?)",
            (cid, r["time"], r["message"], r.get("frequency", "daily"),
             1 if r.get("active", True) else 0),
        )
        db.commit()
        db.close()
    return cid


def update_companion(id_, form):
    db = get_db()
    db.execute(
        "UPDATE companions SET name = ?, personality = ?, traits = ?, notes = ? "
        "WHERE id = ?",
        (form["name"], form["personality"], form["traits"], form["notes"], id_),
    )
    db.execute("DELETE FROM reminders WHERE companion_id = ?", (id_,))
    for r in form.get("reminders", []):
        db.execute(
            "INSERT INTO reminders (companion_id, time, message, frequency, active) "
            "VALUES (?, ?, ?, ?, ?)",
            (id_, r["time"], r["message"], r.get("frequency", "daily"),
             1 if r.get("active", True) else 0),
        )
    db.commit()
    db.close()


def delete_companion(id_):
    db = get_db()
    db.execute("DELETE FROM companions WHERE id = ?", (id_,))
    db.commit()
    db.close()

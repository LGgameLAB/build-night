"""Data model + presets for the Companion Care portal (V1).

Everything lives in SQLite under build-night/instance/ so it survives restarts.
Medical files are stored on disk in build-night/instance/medical_uploads/.
"""
import os
import sqlite3
import uuid
from datetime import datetime

from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
DB_PATH = os.path.join(INSTANCE_DIR, "companion_portal.db")
UPLOAD_DIR = os.path.join(INSTANCE_DIR, "medical_uploads")

# -- Archetypes: the relationship frame ---------------------------------------
# The companion is always clearly an AI; the archetype shapes tone and
# perspective, not identity.
ARCHETYPES = [
    {"value": "friend", "label": "Friend",
     "desc": "Peer-level and casual. Shares observations and asks curious questions."},
    {"value": "neighbor", "label": "Neighbor",
     "desc": "Warm and nearby-feeling. Checks in and offers small kindnesses."},
    {"value": "general", "label": "General companion",
     "desc": "No implied relationship. Warm, attentive, purely companionate."},
    {"value": "custom", "label": "Custom archetype",
     "desc": "Describe your own relationship frame."},
]
ARCHETYPE_VALUES = {a["value"] for a in ARCHETYPES}

# -- Emotional styles: the voice ----------------------------------------------
EMOTIONAL_STYLES = [
    {"value": "warm", "label": "Warm", "desc": "Gentle, caring, affirming."},
    {"value": "funny", "label": "Funny", "desc": "Light humor, playful observations."},
    {"value": "patient", "label": "Patient",
     "desc": "Unhurried, never pressures, comfortable with silence."},
    {"value": "intelligent", "label": "Intelligent",
     "desc": "Thoughtful, well-informed, curious."},
    {"value": "quiet", "label": "Quiet", "desc": "Spare language, calm presence."},
    {"value": "talkative", "label": "Talkative",
     "desc": "Conversational, asks follow-ups, shares small stories."},
    {"value": "playful", "label": "Playful",
     "desc": "Energetic, teases gently, uses emoji sparingly."},
    {"value": "encouraging", "label": "Encouraging",
     "desc": "Celebrates effort, reframes setbacks warmly."},
    {"value": "motivational", "label": "Motivational",
     "desc": "Goal-oriented nudges, tracks progress positively."},
]
STYLE_VALUES = {s["value"] for s in EMOTIONAL_STYLES}

# Pairs that don't compose coherently. Rejected at setup. Add more here.
INCOMPATIBLE_STYLES = [
    ("quiet", "talkative"),
    ("quiet", "playful"),
]

SPEED_OPTIONS = [
    {"value": "slow", "label": "Slow"},
    {"value": "normal", "label": "Normal"},
]
VOCAB_OPTIONS = [
    {"value": "simple", "label": "Simple"},
    {"value": "everyday", "label": "Everyday"},
]

# v1 defaults
DEFAULTS = {
    "archetype": "friend",
    "primary_style": "warm",
    "secondary_style": "encouraging",
    "speed": "slow",
    "vocabulary": "simple",
}

FREQUENCY_OPTIONS = ["daily", "weekdays", "weekends", "weekly"]

ALLOWED_MEDICAL_EXTENSIONS = {"pdf", "txt", "doc", "docx", "rtf",
                              "png", "jpg", "jpeg", "heic"}


def label_for(options, value):
    return next((o["label"] for o in options if o["value"] == value), value)


def desc_for(options, value):
    return next((o["desc"] for o in options if o["value"] == value), "")


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# -- DB setup ------------------------------------------------------------------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    os.makedirs(INSTANCE_DIR, exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS companions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            archetype TEXT NOT NULL,
            custom_archetype_name TEXT NOT NULL DEFAULT '',
            custom_archetype_desc TEXT NOT NULL DEFAULT '',
            primary_style TEXT NOT NULL,
            secondary_style TEXT NOT NULL,
            speed TEXT NOT NULL DEFAULT 'slow',
            vocabulary TEXT NOT NULL DEFAULT 'simple',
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
        CREATE TABLE IF NOT EXISTS medical_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            companion_id INTEGER NOT NULL,
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            FOREIGN KEY (companion_id) REFERENCES companions(id) ON DELETE CASCADE
        );
        """
    )
    db.commit()
    db.close()


# -- Validation ----------------------------------------------------------------
def validate_styles(primary, secondary):
    errors = []
    if primary not in STYLE_VALUES:
        errors.append("Choose a primary emotional style.")
    if secondary not in STYLE_VALUES:
        errors.append("Choose a secondary emotional style.")
    if primary and primary == secondary:
        errors.append("Primary and secondary styles must be different.")
    for a, b in INCOMPATIBLE_STYLES:
        if {primary, secondary} == {a, b}:
            errors.append(
                f"{label_for(EMOTIONAL_STYLES, a)} and "
                f"{label_for(EMOTIONAL_STYLES, b)} don't work together. "
                "Pick a different pair."
            )
    return errors


def validate_archetype(archetype, custom_name):
    errors = []
    if archetype not in ARCHETYPE_VALUES:
        errors.append("Choose an archetype.")
    elif archetype == "custom" and not custom_name:
        errors.append("Give your custom archetype a name.")
    return errors


def validate_profile(p, check_archetype=True):
    errors = []
    if not p.get("name"):
        errors.append("Give your companion a name.")
    if check_archetype:
        errors += validate_archetype(p.get("archetype"),
                                     p.get("custom_archetype_name"))
    errors += validate_styles(p.get("primary_style"), p.get("secondary_style"))
    if p.get("speed") not in {o["value"] for o in SPEED_OPTIONS}:
        errors.append("Choose a conversation speed.")
    if p.get("vocabulary") not in {o["value"] for o in VOCAB_OPTIONS}:
        errors.append("Choose a vocabulary level.")
    return errors


def allowed_medical_file(filename):
    return ("." in filename
            and filename.rsplit(".", 1)[1].lower() in ALLOWED_MEDICAL_EXTENSIONS)


# -- Reads ---------------------------------------------------------------------
def _row_to_companion(row):
    return {k: row[k] for k in row.keys()}


def get_companion(id_):
    db = get_db()
    row = db.execute("SELECT * FROM companions WHERE id = ?", (id_,)).fetchone()
    if not row:
        db.close()
        return None
    c = _row_to_companion(row)
    c["reminders"] = _get_reminders(db, id_)
    c["medical_files"] = _get_medical_files(db, id_)
    db.close()
    return c


def list_companions():
    db = get_db()
    rows = db.execute("SELECT * FROM companions ORDER BY id DESC").fetchall()
    companions = []
    for row in rows:
        c = _row_to_companion(row)
        c["reminders"] = _get_reminders(db, c["id"])
        companions.append(c)
    db.close()
    return companions


def _get_reminders(db, companion_id):
    rows = db.execute(
        "SELECT id, time, message, frequency, active FROM reminders "
        "WHERE companion_id = ? ORDER BY time", (companion_id,)
    ).fetchall()
    return [{"id": r["id"], "time": r["time"], "message": r["message"],
             "frequency": r["frequency"], "active": bool(r["active"])}
            for r in rows]


def _get_medical_files(db, companion_id):
    rows = db.execute(
        "SELECT id, original_name, stored_name, uploaded_at FROM medical_files "
        "WHERE companion_id = ? ORDER BY id", (companion_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_medical_file(companion_id, file_id):
    db = get_db()
    row = db.execute(
        "SELECT * FROM medical_files WHERE id = ? AND companion_id = ?",
        (file_id, companion_id),
    ).fetchone()
    db.close()
    return dict(row) if row else None


# -- Writes --------------------------------------------------------------------
def _insert_reminders(db, cid, reminders):
    for r in reminders:
        db.execute(
            "INSERT INTO reminders (companion_id, time, message, frequency, active) "
            "VALUES (?, ?, ?, ?, ?)",
            (cid, r["time"], r["message"], r.get("frequency", "daily"),
             1 if r.get("active", True) else 0),
        )


def create_companion(p):
    db = get_db()
    cur = db.execute(
        "INSERT INTO companions (name, archetype, custom_archetype_name, "
        "custom_archetype_desc, primary_style, secondary_style, speed, "
        "vocabulary, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (p["name"], p["archetype"], p.get("custom_archetype_name", ""),
         p.get("custom_archetype_desc", ""), p["primary_style"],
         p["secondary_style"], p["speed"], p["vocabulary"], p.get("notes", "")),
    )
    cid = cur.lastrowid
    _insert_reminders(db, cid, p.get("reminders", []))
    db.commit()
    db.close()
    return cid


def update_companion(id_, p):
    """Update voice, notes and reminders. The archetype is NOT changed here;
    use reset_archetype for that."""
    db = get_db()
    db.execute(
        "UPDATE companions SET name = ?, primary_style = ?, secondary_style = ?, "
        "speed = ?, vocabulary = ?, notes = ? WHERE id = ?",
        (p["name"], p["primary_style"], p["secondary_style"], p["speed"],
         p["vocabulary"], p.get("notes", ""), id_),
    )
    db.execute("DELETE FROM reminders WHERE companion_id = ?", (id_,))
    _insert_reminders(db, id_, p.get("reminders", []))
    db.commit()
    db.close()


def reset_archetype(id_, archetype, custom_name="", custom_desc=""):
    db = get_db()
    db.execute(
        "UPDATE companions SET archetype = ?, custom_archetype_name = ?, "
        "custom_archetype_desc = ? WHERE id = ?",
        (archetype, custom_name if archetype == "custom" else "",
         custom_desc if archetype == "custom" else "", id_),
    )
    db.commit()
    db.close()


def add_medical_file(companion_id, file_storage):
    """Save an uploaded werkzeug FileStorage. Returns True if saved."""
    original = file_storage.filename or ""
    if not original or not allowed_medical_file(original):
        return False
    safe = secure_filename(original) or "file"
    stored = f"{uuid.uuid4().hex}_{safe}"
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    file_storage.save(os.path.join(UPLOAD_DIR, stored))
    db = get_db()
    db.execute(
        "INSERT INTO medical_files (companion_id, original_name, stored_name, "
        "uploaded_at) VALUES (?, ?, ?, ?)",
        (companion_id, original, stored, now_iso()),
    )
    db.commit()
    db.close()
    return True


def _remove_stored_file(stored_name):
    path = os.path.join(UPLOAD_DIR, stored_name)
    if os.path.exists(path):
        os.remove(path)


def delete_medical_file(companion_id, file_id):
    f = get_medical_file(companion_id, file_id)
    if not f:
        return
    _remove_stored_file(f["stored_name"])
    db = get_db()
    db.execute("DELETE FROM medical_files WHERE id = ?", (file_id,))
    db.commit()
    db.close()


def delete_companion(id_):
    db = get_db()
    files = _get_medical_files(db, id_)
    db.execute("DELETE FROM companions WHERE id = ?", (id_,))
    db.commit()
    db.close()
    for f in files:
        _remove_stored_file(f["stored_name"])

"""Flask app for the Companion Care family portal (V1).

Run from build-night/:   flask --app src.app run
Run from build-night/src: flask run

Routes:
  GET  /                                - Home + list of companions
  GET  /create                          - Create form (archetype + emotional style)
  POST /create                          - Create the companion, reminders, files
  GET  /<cid>                           - Companion detail / edit page
  POST /<cid>/edit                      - Save voice, notes, reminders
  POST /<cid>/reset-archetype           - Explicitly reset the archetype
  POST /<cid>/files                     - Upload more medical files
  GET  /<cid>/files/<fid>               - Download a medical file
  POST /<cid>/files/<fid>/delete        - Delete a medical file
  POST /<cid>/delete                    - Delete a companion
  GET  /<cid>/report                    - Companion overview report
"""
from flask import (Flask, render_template, request, redirect, url_for,
                   send_from_directory, abort, flash)

from . import models, soul

app = Flask(__name__)
app.config["SECRET_KEY"] = "dev-only-change-me"     # needed for flash messages
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB per request

# `flask run` skips the __main__ block, so create tables at import time.
models.init_db()

COLORS = {
    "bg": "#fffaf0",
    "card": "#ffffff",
    "ink": "#5d4037",
    "muted": "#8d6e63",
    "accent": "#f9a825",
    "accent2": "#e8803a",
    "soft": "#f3e8d5",
    "green": "#7cb342",
    "red": "#c62828",
    "mint": "#a8e6cf",
    "mint_ink": "#1e5e46",
}


@app.context_processor
def inject_globals():
    return {
        "colors": COLORS,
        "archetypes": models.ARCHETYPES,
        "styles": models.EMOTIONAL_STYLES,
        "incompatible": models.INCOMPATIBLE_STYLES,
        "speeds": models.SPEED_OPTIONS,
        "vocabs": models.VOCAB_OPTIONS,
        "frequencies": models.FREQUENCY_OPTIONS,
        "allowed_ext": sorted(models.ALLOWED_MEDICAL_EXTENSIONS),
        "label_for": models.label_for,
    }


# -- Helpers -------------------------------------------------------------------
def parse_reminders(form):
    """Reminder rows are posted as rem_<n>, time_<n>, msg_<n>, freq_<n>, active_<n>."""
    indexes = sorted(
        int(k.split("_", 1)[1]) for k in form
        if k.startswith("rem_") and k.split("_", 1)[1].isdigit()
    )
    reminders = []
    for n in indexes:
        time = form.get(f"time_{n}", "").strip()
        message = form.get(f"msg_{n}", "").strip()
        frequency = form.get(f"freq_{n}", "daily")
        if frequency not in models.FREQUENCY_OPTIONS:
            frequency = "daily"
        active = form.get(f"active_{n}") == "on"
        if time or message:
            reminders.append({"time": time, "message": message,
                              "frequency": frequency, "active": active})
    return reminders


def parse_voice(form):
    return {
        "primary_style": form.get("primary_style", ""),
        "secondary_style": form.get("secondary_style", ""),
        "speed": form.get("speed", ""),
        "vocabulary": form.get("vocabulary", ""),
        "notes": form.get("notes", "").strip(),
    }


def save_uploads(cid, files):
    skipped = []
    for f in files:
        if not f or not f.filename:
            continue
        if not models.add_medical_file(cid, f):
            skipped.append(f.filename)
    if skipped:
        flash("Skipped unsupported file(s): " + ", ".join(skipped))


@app.errorhandler(413)
def too_large(_e):
    flash("That upload is too large. Files must total 16 MB or less.")
    return redirect(request.referrer or url_for("index"))


# -- Routes --------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html", title="Companion Care",
                           companions=models.list_companions())


@app.route("/create", methods=["GET"])
def create_companion():
    form = dict(models.DEFAULTS, name="", custom_archetype_name="",
                custom_archetype_desc="", notes="")
    return render_template("create.html", title="Create a Companion",
                           form=form, reminders=[], errors=[])


@app.route("/create", methods=["POST"])
def create_companion_post():
    data = request.form
    profile = {
        "name": data.get("name", "").strip(),
        "archetype": data.get("archetype", ""),
        "custom_archetype_name": data.get("custom_archetype_name", "").strip(),
        "custom_archetype_desc": data.get("custom_archetype_desc", "").strip(),
        **parse_voice(data),
        "reminders": parse_reminders(data),
    }
    errors = models.validate_profile(profile)
    files = request.files.getlist("medical_files")
    bad = [f.filename for f in files
           if f and f.filename and not models.allowed_medical_file(f.filename)]
    if bad:
        errors.append("Unsupported file type: " + ", ".join(bad)
                      + ". Allowed: " + ", ".join(sorted(models.ALLOWED_MEDICAL_EXTENSIONS)))
    if errors:
        # Re-show the form with what they typed (file inputs can't be refilled).
        return render_template("create.html", title="Create a Companion",
                               form=profile, reminders=profile["reminders"],
                               errors=errors), 400

    cid = models.create_companion(profile)
    save_uploads(cid, files)
    flash(f"{profile['name']} is ready.")
    try:
        path = soul.write_soul(models.get_companion(cid))
        flash(f"Personality written to {path}.")
    except OSError as e:
        flash(f"Companion saved, but soul.md couldn't be written: {e}")
    return redirect(url_for("companion", cid=cid))


@app.route("/<int:cid>")
def companion(cid):
    c = models.get_companion(cid)
    if c is None:
        return redirect(url_for("index"))
    return render_template("companion.html", title=c["name"], c=c, errors=[])


@app.route("/<int:cid>/edit", methods=["POST"])
def companion_edit(cid):
    c = models.get_companion(cid)
    if c is None:
        return redirect(url_for("index"))
    profile = {"name": request.form.get("name", c["name"]).strip(),
               **parse_voice(request.form),
               "reminders": parse_reminders(request.form)}
    errors = models.validate_profile(profile, check_archetype=False)
    if errors:
        c.update({k: v for k, v in profile.items()})
        return render_template("companion.html", title=c["name"], c=c,
                               errors=errors), 400
    models.update_companion(cid, profile)
    flash("Changes saved.")
    return redirect(url_for("companion", cid=cid))


@app.route("/<int:cid>/reset-archetype", methods=["POST"])
def reset_archetype(cid):
    c = models.get_companion(cid)
    if c is None:
        return redirect(url_for("index"))
    if request.form.get("confirm_reset") != "on":
        flash("Tick the confirmation box to reset the archetype.")
        return redirect(url_for("companion", cid=cid))
    archetype = request.form.get("archetype", "")
    name = request.form.get("custom_archetype_name", "").strip()
    desc = request.form.get("custom_archetype_desc", "").strip()
    errors = models.validate_archetype(archetype, name)
    if errors:
        flash(" ".join(errors))
        return redirect(url_for("companion", cid=cid))
    models.reset_archetype(cid, archetype, name, desc)
    flash("Archetype reset.")
    return redirect(url_for("companion", cid=cid))


@app.route("/<int:cid>/files", methods=["POST"])
def upload_files(cid):
    if models.get_companion(cid) is None:
        return redirect(url_for("index"))
    save_uploads(cid, request.files.getlist("medical_files"))
    return redirect(url_for("companion", cid=cid) + "#medical")


@app.route("/<int:cid>/files/<int:fid>")
def download_file(cid, fid):
    f = models.get_medical_file(cid, fid)
    if f is None:
        abort(404)
    return send_from_directory(models.UPLOAD_DIR, f["stored_name"],
                               as_attachment=True,
                               download_name=f["original_name"])


@app.route("/<int:cid>/files/<int:fid>/delete", methods=["POST"])
def delete_file(cid, fid):
    models.delete_medical_file(cid, fid)
    return redirect(url_for("companion", cid=cid) + "#medical")


@app.route("/<int:cid>/delete", methods=["POST"])
def companion_delete(cid):
    models.delete_companion(cid)
    return redirect(url_for("index"))


def _a(word):
    return "an" if word[:1].lower() in "aeiou" else "a"


@app.route("/<int:cid>/report")
def report(cid):
    c = models.get_companion(cid)
    if c is None:
        return redirect(url_for("index"))

    if c["archetype"] == "custom":
        arche_label = c["custom_archetype_name"] or "Custom"
        arche_desc = c["custom_archetype_desc"]
    else:
        arche_label = models.label_for(models.ARCHETYPES, c["archetype"])
        arche_desc = models.desc_for(models.ARCHETYPES, c["archetype"])
    primary = models.label_for(models.EMOTIONAL_STYLES, c["primary_style"])
    secondary = models.label_for(models.EMOTIONAL_STYLES, c["secondary_style"])

    lines = [
        f"{c['name']} is an AI companion who takes the role of "
        f"{_a(arche_label)} {arche_label.lower()}." + (f" {arche_desc}" if arche_desc else ""),
        f"Voice: mainly {primary.lower()} "
        f"({models.desc_for(models.EMOTIONAL_STYLES, c['primary_style']).lower().rstrip('.')}), "
        f"with a touch of {secondary.lower()} "
        f"({models.desc_for(models.EMOTIONAL_STYLES, c['secondary_style']).lower().rstrip('.')}).",
        f"Conversation speed: {models.label_for(models.SPEED_OPTIONS, c['speed']).lower()}. "
        f"Vocabulary: {models.label_for(models.VOCAB_OPTIONS, c['vocabulary']).lower()}. "
        "All communication is text only.",
    ]
    if c["notes"]:
        lines.append("A note from the family: " + c["notes"].rstrip(".") + ".")
    active = [r for r in c["reminders"] if r["active"]]
    if active:
        lines.append("Active reminders: " + "; ".join(
            f"{r['time']} ({r['frequency']}): {r['message']}" for r in active) + ".")
    elif c["reminders"]:
        lines.append("Reminders are set up but all are paused.")
    if c["medical_files"]:
        n = len(c["medical_files"])
        lines.append(f"{n} medical file{'s' if n != 1 else ''} on record.")

    return render_template("report.html", title="Companion Report", c=c,
                           lines=lines)


if __name__ == "__main__":
    app.run(debug=True)

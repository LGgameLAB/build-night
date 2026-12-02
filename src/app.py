"""Flask app for the Companion Care family portal (V1).

Routes:
  GET  /                  - Home + list of companions
  GET  /create            - Create a new companion (personality picker)
  POST /create            - Create the companion + its reminders
  GET  /<int:cid>         - Companion detail page (edit traits)
  POST /<int:cid>/edit    - Save updated traits/traits
  POST /<int:cid>/delete  - Delete a companion
  GET  /<int:cid>/report  - Generated companion overview report
"""
from flask import Flask, render_template, request, redirect, url_for

from . import models

app = Flask(__name__)

# Friendly warm palette
COLORS = {
    "bg": "#fffaf0",
    "card": "#ffffff",
    "ink": "#5d4037",
    "muted": "#8d6e63",
    "accent": "#f9a825",  # warm mustard
    "accent2": "#e8803a",
    "soft": "#f3e8d5",
    "green": "#7cb342",
    "red": "#c62828",
}


@app.route("/")
def index():
    companions = models.list_companions()
    return render_template(
        "index.html",
        title="Companion Care",
        colors=COLORS,
        companions=companions,
    )


@app.route("/create", methods=["GET"])
def create_companion():
    return render_template(
        "create.html",
        title="Create a Companion",
        personalities=models.PERSONALITIES,
        traits=models.ALL_TRAITS,
        frequencies=models.FREQUENCY_OPTIONS,
        colors=COLORS,
    )


@app.route("/create", methods=["POST"])
def create_companion_post():
    data = request.form
    reminders = []
    for key in sorted(k for k in data if k.startswith("rem_")):
        _, _, n = key.partition("_")  # "rem_0", "rem_1"
        time = data.get(f"time_{n}", "").strip()
        message = data.get(f"msg_{n}", "").strip()
        frequency = data.get(f"freq_{n}", "daily")
        active = data.get(f"active_{n}") == "on"
        if time or message:
            reminders.append(
                {"time": time, "message": message,
                 "frequency": frequency, "active": active}
            )
    cid = models.create_companion(
        {"name": data.get("name", "").strip(),
         "personality": data.get("personality", ""),
         "traits": data.get("traits", "").strip(),
         "notes": data.get("notes", "").strip(),
         "reminders": reminders},
    )
    if cid is None:
        return redirect(url_for("create_companion"))
    return redirect(url_for("companion", cid=cid))


@app.route("/<int:cid>")
def companion(cid):
    c = models.get_companion(cid)
    if c is None:
        return redirect(url_for("index"))
    return render_template(
        "companion.html",
        title=c["name"],
        c=c,
        personalities=models.PERSONALITIES,
        traits=models.ALL_TRAITS,
        frequencies=models.FREQUENCY_OPTIONS,
        colors=COLORS,
    )


@app.route("/<int:cid>/edit", methods=["POST"])
def companion_edit(cid):
    c = models.get_companion(cid)
    if c is None:
        return redirect(url_for("index"))
    reminders = []
    for key in sorted(k for k in request.form if k.startswith("rem_")):
        _, _, n = key.partition("_")
        time = request.form.get(f"time_{n}", "").strip()
        message = request.form.get(f"msg_{n}", "").strip()
        frequency = request.form.get(f"freq_{n}", "daily")
        active = request.form.get(f"active_{n}") == "on"
        if time or message:
            reminders.append(
                {"time": time, "message": message,
                 "frequency": frequency, "active": active}
            )
    # Always pass every current trait so the family can toggle
    all_traits = models.ALL_TRAITS
    current_traits = set(c["traits"])
    traits = []
    for t in all_traits:
        traits.append({"label": t, "active": t in current_traits})
    models.update_companion(
        cid,
        {"name": c["name"],
         "personality": request.form.get("personality", c["personality"]),
         "traits": ",".join(t["label"] for t in traits if t["active"]),
         "notes": request.form.get("notes", "").strip(),
         "reminders": reminders},
    )
    return redirect(url_for("companion", cid=cid))


@app.route("/<int:cid>/delete", methods=["POST"])
def companion_delete(cid):
    models.delete_companion(cid)
    return redirect(url_for("index"))


@app.route("/<int:cid>/report")
def report(cid):
    c = models.get_companion(cid)
    if c is None:
        return redirect(url_for("index"))
    # --- generate a simple report from the companion's profile -------------
    personality = next(
        (p for p in models.PERSONALITIES if p["value"] == c["personality"]),
        None,
    )
    lines = []
    if personality:
        lines.append(f"The {c['name']} is a {personality['label'].lower()}.")
        lines.append(
            f"Her personality: {personality['desc'].lower()}."
        )
    if c["traits"]:
        lines.append(
            "Traits she is known for: "
            + ", ".join(c["traits"]) + "."
        )
    if c["notes"]:
        lines.append("A note from the family: " + c["notes"] + ".")
    if c["reminders"]:
        active = [r for r in c["reminders"] if r["active"]]
        lines.append(
            "Reminders she can give: " + "; ".join(
                f"{r['time']} — {r['message']}" for r in active
            )
            + ("; all reminders are currently active."
               if active else ".")
        )
    report = "\n".join(lines) if lines else "No report available yet."
    return render_template(
        "report.html",
        title="Companion Report",
        c=c,
        lines=lines,
        report=report,
        colors=COLORS,
    )


if __name__ == "__main__":
    models.init_db()
    app.run(debug=True)

"""Write a companion's personality to ~/.hermes/soul.md.

Called when a companion is created. The file is overwritten each time.
Set HERMES_SOUL_PATH to write somewhere else (handy for testing).
"""
import os
import tempfile

from . import models


def soul_path():
    return os.environ.get(
        "HERMES_SOUL_PATH",
        os.path.join(os.path.expanduser("~"), ".hermes", "SOUL.md"),
    )


def build_soul(c):
    """Return the soul.md text for a companion dict."""
    if c["archetype"] == "custom":
        arche_label = c.get("custom_archetype_name") or "Custom"
        arche_desc = c.get("custom_archetype_desc") or "User-defined relationship frame."
    else:
        arche_label = models.label_for(models.ARCHETYPES, c["archetype"])
        arche_desc = models.desc_for(models.ARCHETYPES, c["archetype"])

    def style(value):
        return (f"{models.label_for(models.EMOTIONAL_STYLES, value)}: "
                f"{models.desc_for(models.EMOTIONAL_STYLES, value)}")

    return "\n".join([
        f"""You are an AI companion named {c['name']}. Always be clear that you are an AI. You have the following personality archetype that
        defines your identity. {arche_label} and {arche_desc}. When speaking you also have the following emotional style of speech:
        {style(c['primary_style'])}
        {style(c['secondary_style'])}
        You also have the following delivery characteristics:
        Conversation speed: {models.label_for(models.SPEED_OPTIONS, c['speed'])}
        Vocabulary: {models.label_for(models.VOCAB_OPTIONS, c['vocabulary'])}
        """,
    ])


def write_soul(c):
    """Overwrite soul.md atomically. Returns the path written."""
    path = soul_path()
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    # Write to a temp file first so a crash never leaves a half-written soul.md.
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".soul-", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(build_soul(c))
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return path

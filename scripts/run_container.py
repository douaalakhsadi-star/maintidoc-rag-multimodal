"""Entree Docker : charge les cles locales sans les incorporer dans l'image."""

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote


def load_settings(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > 65_536:
        raise ValueError("Session locale absente ou invalide.")
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        raise ValueError("Session locale illisible.") from None
    if not isinstance(settings, dict):
        raise TypeError("Session locale invalide.")
    for key in ("web_key", "bot_key"):
        value = settings.get(key)
        if not isinstance(value, str) or not 32 <= len(value) <= 500 or any(c.isspace() for c in value):
            raise ValueError("Cle locale absente ou invalide.")
    user = settings.get("user_id")
    if not isinstance(user, str) or not user or "," in user or len(user) > 200:
        raise ValueError("Operateur local invalide.")
    for key in ("external_user_id", "discord_guild_id"):
        value = settings.get(key)
        if type(value) is not int or not 1 <= value < 2**63:
            raise ValueError("Identifiant local absent ou invalide.")
    if settings.get("messaging_platform") != "discord":
        raise ValueError("Configurer Discord localement avant le lancement Docker.")
    return settings


def environment_for(role, settings, current):
    if role not in {"api", "web", "bot"}:
        raise ValueError("Role de conteneur inconnu.")
    env = dict(current)
    # Valeurs issues exclusivement de la configuration privee du serveur.
    if role == "api":
        env.update(
            MAINTIDOC_WEB_BACKEND_KEY=settings["web_key"],
            MAINTIDOC_BOT_BACKEND_KEY=settings["bot_key"],
            MAINTIDOC_MESSAGING_PLATFORM="discord",
            MAINTIDOC_DISCORD_GUILD_ID=str(settings["discord_guild_id"]),
            MAINTIDOC_DOCUMENT_ADMINS=settings["user_id"],
        )
        password = env.pop("POSTGRES_PASSWORD", "maintidoc_local")
        env["DATABASE_URL"] = "postgresql://maintidoc:" + quote(password, safe="") + "@db:5432/maintidoc"
    elif role == "web":
        env.update(
            MAINTIDOC_WEB_BACKEND_KEY=settings["web_key"],
            MAINTIDOC_WEB_USER_ID=str(settings["external_user_id"]),
        )
    return env


def command_for(role):
    commands = {
        "api": [sys.executable, "-m", "uvicorn", "maintidoc.api.backend:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8004", "--workers", "1", "--no-access-log"],
        "web": [sys.executable, "-m", "streamlit", "run", "/app/app_maintidoc.py", "--server.address", "0.0.0.0", "--server.port", "8505", "--server.headless", "true", "--browser.gatherUsageStats", "false"],
        "bot": [sys.executable, "/app/bot_discord_etape4.py"],
    }
    if role not in commands:
        raise ValueError("Role de conteneur inconnu.")
    return commands[role]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("api", "web", "bot"))
    role = parser.parse_args().role
    try:
        settings = load_settings(os.environ.get("MAINTIDOC_SESSION_FILE", "/run/maintidoc/web_session.json"))
        env = environment_for(role, settings, os.environ)
        command = command_for(role)
    except (TypeError, ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
    # Le remplacement de processus transmet directement les signaux d'arret.
    os.execvpe(command[0], command, env)


if __name__ == "__main__":
    main()

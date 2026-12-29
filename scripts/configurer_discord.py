"""Associer un compte Discord a l'operateur Web existant (administrateur local)."""

import getpass
import json
import os
from pathlib import Path

from maintidoc.security.identities import IdentityDirectory


def configure(data, guild_id, discord_user_id, token):
    if type(guild_id) is not int or not 1 <= guild_id < 2**63:
        raise ValueError("Identifiant serveur invalide.")
    if type(discord_user_id) is not int or not 1 <= discord_user_id < 2**63:
        raise ValueError("Identifiant utilisateur invalide.")
    if (
        not isinstance(token, str)
        or not 30 <= len(token) <= 500
        or any(c.isspace() for c in token)
    ):
        raise ValueError("Jeton invalide.")
    data = Path(data)
    settings_path = data / "web_session.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    directory = IdentityDirectory(data / "maintenance.sqlite3")
    web_user = directory.resolve(settings["external_user_id"], platform="web")
    if web_user.user_id != settings["user_id"]:
        raise PermissionError("Identite locale incoherente.")
    directory.link_account(web_user.user_id, discord_user_id, platform="discord")
    settings["messaging_platform"] = "discord"
    settings["discord_guild_id"] = guild_id
    # Ces fichiers sont exclusivement dans data/, ignore par Git.
    for path, value in (
        (data / "discord_secret.json", {"token": token}),
        (settings_path, settings),
    ):
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    return web_user.user_id


def main():
    from dotenv import load_dotenv

    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    data = Path(os.environ.get("MAINTIDOC_ETAPE4_DATA", str(root / "data" / "etape4")))
    if not (data / "web_session.json").is_file():
        raise SystemExit(
            "Lancez d abord MaintiDoc avec lancer_maintidoc.py pour preparer l identite locale."
        )
    print(
        "Configuration locale : les droits du compte Web seront partages avec ce compte Discord."
    )
    try:
        guild_id = int(input("Identifiant du serveur Discord MaintiDoc : ").strip())
        user_id = int(input("Votre identifiant utilisateur Discord : ").strip())
        token = getpass.getpass(
            "Jeton secret du BOT Discord (saisie masquee) : "
        ).strip()
        user = configure(data, guild_id, user_id, token)
    except (ValueError, PermissionError):
        raise SystemExit(
            "Configuration refusee. Verifiez les identifiants et le jeton saisis."
        ) from None
    print("Compte Discord associe a : " + user + ". Aucun secret affiche.")
    print(
        "Redemarrez lancer_maintidoc.py, puis lancez bot_discord_etape4.py dans un autre terminal."
    )


if __name__ == "__main__":
    main()

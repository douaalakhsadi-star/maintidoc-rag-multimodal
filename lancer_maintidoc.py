"""Lance l'interface Web unique et FastAPI ; le bot se lance separement."""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import httpx

from maintidoc.security.identities import IdentityDirectory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--user", required=True, help="Identite attribuee par l administrateur local"
    )
    parser.add_argument(
        "--include-existing-documents",
        action="store_true",
        help="Autoriser explicitement cet utilisateur local sur les PDF deja indexes",
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    from dotenv import load_dotenv

    load_dotenv(root / ".env")
    data = Path(
        os.environ.get("MAINTIDOC_ETAPE4_DATA", str(root / "data" / "etape4"))
    ).resolve()
    directory = IdentityDirectory(data / "maintenance.sqlite3")
    settings_path = data / "web_session.json"
    if settings_path.exists():
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        if settings["user_id"] != args.user:
            raise SystemExit(
                "Cette installation Web locale est attribuee a un autre operateur."
            )
        if (
            directory.resolve(settings["external_user_id"], platform="web").user_id
            != args.user
        ):
            raise SystemExit("Identite locale incoherente.")
    else:
        settings = {
            "user_id": args.user,
            "external_user_id": 1,
            "web_key": secrets.token_urlsafe(32),
            "bot_key": secrets.token_urlsafe(32),
        }
        # Une identite Web, sans attribuer de faux compte Telegram.
        directory.register(
            args.user, settings["external_user_id"], platform="web", can_create=True
        )
        with settings_path.open("x", encoding="utf-8") as handle:
            json.dump(settings, handle)
    if args.include_existing_documents:
        try:
            from maintidoc.store import Store

            store = Store()
            store.initialize()
            documents = store.documents()
            for document in documents:
                directory.grant_document(args.user, document["id"])
            print(
                "Acces documentaire attribue : "
                + str(len(documents))
                + " PDF existant(s)."
            )
        except Exception:  # noqa: BLE001 - Frontiere de lancement : maintenance accessible sans index.
            print(
                "PGVector indisponible : les PDF existants ne sont pas encore attribues."
            )
            print(
                "Demarrez PostgreSQL puis relancez avec --include-existing-documents."
            )
    env = dict(os.environ)
    env.update(
        MAINTIDOC_ETAPE4_DATA=str(data),
        MAINTIDOC_WEB_BACKEND_KEY=settings["web_key"],
        MAINTIDOC_BOT_BACKEND_KEY=settings["bot_key"],
        MAINTIDOC_MESSAGING_PLATFORM=settings.get("messaging_platform", "telegram"),
        MAINTIDOC_DISCORD_GUILD_ID=str(settings.get("discord_guild_id", "")),
        MAINTIDOC_DOCUMENT_ADMINS=args.user,
        MAINTIDOC_WEB_USER_ID=str(settings["external_user_id"]),
        MAINTIDOC_BACKEND_URL="http://127.0.0.1:8004",
    )
    # Ne pas interagir avec un serveur deja present sur ce port.
    import socket

    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8004)) == 0:
            raise SystemExit(
                "Le port 8004 est deja occupe. Arretez le lancement precedent avant de relancer."
            )
    with (data / "backend.log").open("a", encoding="utf-8") as log:
        backend = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "maintidoc.api.backend:app_factory",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                "8004",
                "--workers",
                "1",
                "--no-access-log",
            ],
            cwd=root,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            ready = False
            for _ in range(80):
                if backend.poll() is not None:
                    break
                try:
                    with httpx.Client(timeout=1, trust_env=False) as client:
                        ready = (
                            client.get(
                                env["MAINTIDOC_BACKEND_URL"] + "/health"
                            ).status_code
                            == 200
                        )
                    if ready:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
            if not ready:
                raise SystemExit(
                    "Backend non demarre. Consultez data/etape4/backend.log sans partager de secrets."
                )
            print("MaintiDoc : http://127.0.0.1:8505 — operateur local " + args.user)
            print("Ctrl+C pour arreter l interface et son backend.")
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "streamlit",
                    "run",
                    str(root / "app_maintidoc.py"),
                    "--server.address",
                    "127.0.0.1",
                    "--server.port",
                    "8505",
                ],
                cwd=root,
                env=env,
                check=True,
            )
        except KeyboardInterrupt:
            pass
        finally:
            if backend.poll() is None:
                backend.terminate()
                try:
                    backend.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    backend.kill()
                    backend.wait(timeout=5)


if __name__ == "__main__":
    main()

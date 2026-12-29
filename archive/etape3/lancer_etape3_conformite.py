"""Lanceur administrateur local de demonstration ; pas une connexion web OIDC."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from maintidoc.security.authorization import AuthorizationStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--user", required=True, help="Identifiant local attribue a cet operateur"
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    data = root / "data"
    authorization = AuthorizationStore(data / "maintenance_etape3.sqlite3")
    session_path = data / "etape3_session_locale.json"
    if session_path.exists():
        session = json.loads(session_path.read_text(encoding="utf-8"))
        if session["user_id"] != args.user:
            raise SystemExit("Ce lancement est attribue a un autre utilisateur local.")
        identity = authorization.identity(session["credential"], "POMPE-DEMO-01")
        if identity != args.user:
            raise SystemExit("Session locale invalide.")
    else:
        key = authorization.provision_user(args.user, "POMPE-DEMO-01", can_create=True)
        session = {"user_id": args.user, "credential": key}
        # data/ est ignore par Git. Ne jamais partager ce fichier secret.
        with session_path.open("x", encoding="utf-8") as handle:
            json.dump(session, handle)
    env = dict(os.environ)
    env["MAINTIDOC_ETAPE3_USER_KEY"] = session["credential"]
    print("Demonstration locale attribuee a : " + args.user)
    print("Interface : http://127.0.0.1:8504. Aucun service reel connecte.")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(root / "archive" / "etape3" / "app_etape3_conformite.py"),
            "--server.address",
            "127.0.0.1",
            "--server.port",
            "8504",
        ],
        cwd=root,
        env=env,
        check=True,
    )


if __name__ == "__main__":
    main()

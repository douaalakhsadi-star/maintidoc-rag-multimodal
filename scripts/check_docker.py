"""Controle HTTP depuis le conteneur API ; aucun jeton ni document n'est affiche."""

import json
import os
import urllib.error
import urllib.request

from scripts.run_container import load_settings


def main():
    settings = load_settings(os.environ.get("MAINTIDOC_SESSION_FILE", "/run/maintidoc/web_session.json"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for path in ("/session", "/documents"):
        request = urllib.request.Request(
            "http://127.0.0.1:8004" + path,
            data=json.dumps({"external_user_id": settings["external_user_id"]}).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + settings["web_key"]},
            method="POST",
        )
        try:
            with opener.open(request, timeout=30) as response:
                value = json.load(response)
            if path == "/session" and value.get("user_id") != settings["user_id"]:
                raise SystemExit("Identite Web inattendue.")
        except urllib.error.HTTPError as error:
            raise SystemExit(f"Controle {path} refuse : HTTP {error.code}.") from None
        except (urllib.error.URLError, ValueError):
            raise SystemExit("API inaccessible ou reponse invalide.") from None
        print(path + " : OK")
    with opener.open("http://ollama:11434/api/tags", timeout=10) as response:
        available = {item.get("name") for item in json.load(response).get("models", [])}
    expected = {os.environ.get("CHAT_MODEL", "qwen2.5:7b"), os.environ.get("VISION_MODEL", "qwen2.5vl:3b")}
    if not expected <= available:
        raise SystemExit("Les deux modeles Ollama ne sont pas encore disponibles dans Docker.")
    print("Modeles Ollama : disponibles (inference non testee).")


if __name__ == "__main__":
    main()

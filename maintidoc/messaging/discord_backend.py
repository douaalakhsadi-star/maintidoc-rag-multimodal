"""Client prive Discord -> FastAPI ; les identifiants viennent des interactions."""

import re
from urllib.parse import urlsplit

import httpx


class BotBackendError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


class DiscordBackend:
    def __init__(self, url, key, guild_id, *, transport=None):
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
        ):
            raise ValueError("Adresse backend invalide.")
        if type(guild_id) is not int or not 1 <= guild_id < 2**63:
            raise ValueError("Identifiant serveur invalide.")
        self.url = url.rstrip("/")
        self._key = key
        self.guild_id = guild_id
        self._transport = transport

    async def post(self, user_id, path, **values):
        if type(user_id) is not int or not 1 <= user_id < 2**63:
            raise ValueError("Identifiant Discord invalide.")
        if (
            not path.startswith("/")
            or "external_user_id" in values
            or "telegram_user_id" in values
        ):
            raise ValueError("Requete client invalide.")
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(600, connect=10),
                trust_env=False,
                transport=self._transport,
            ) as client:
                response = await client.post(
                    self.url + path,
                    headers={
                        "Authorization": "Bearer " + self._key,
                        "X-MaintiDoc-Guild-ID": str(self.guild_id),
                    },
                    json={"external_user_id": user_id, **values},
                )
            if response.status_code >= 400:
                messages = {
                    400: "Contenu invalide.",
                    401: "Liaison bot non authentifiee.",
                    403: "Compte, document ou action non autorise.",
                    409: "Demande deja creee ou annulee.",
                    413: "Fichier trop volumineux.",
                    422: "Requete invalide.",
                    429: "Limite atteinte. Reessayez dans une minute.",
                    503: "Service documentaire indisponible ou occupe.",
                }
                raise BotBackendError(
                    response.status_code,
                    messages.get(response.status_code, "Erreur du backend."),
                )
            return response.json()
        except httpx.ReadTimeout:
            raise BotBackendError(
                504, "Délai de réponse dépassé (10 min). Le traitement peut encore être en cours."
            ) from None
        except httpx.HTTPError:
            raise BotBackendError(
                503, "Backend inaccessible. Verifiez que MaintiDoc est lance."
            ) from None


def workflow_path(workflow_id):
    if not re.fullmatch(r"[0-9a-f]{32}", workflow_id):
        raise ValueError("Identifiant de workflow invalide.")
    return "/workflows/" + workflow_id


def choose_document(documents, selection=None):
    if not documents:
        raise ValueError("Aucun PDF autorise. Demandez un acces a l administrateur.")
    if selection is None or not selection.strip():
        if len(documents) == 1:
            return documents[0]["id"]
        raise ValueError(
            "Plusieurs PDF disponibles : utilisez /documents puis precisez document."
        )
    selection = selection.strip()
    matches = [
        row
        for row in documents
        if row["name"].casefold() == selection.casefold()
        or (len(selection) >= 8 and row["id"].startswith(selection))
    ]
    if len(matches) != 1:
        raise ValueError("Document introuvable ou ambigu. Consultez /documents.")
    return matches[0]["id"]


def text_chunks(text, maximum=1800):
    """Respecte la limite Discord meme pour les caracteres UTF-16 doubles."""
    if not text:
        return ["Aucun resultat."]
    chunks, current, units = [], [], 0
    for character in text:
        size = 2 if ord(character) > 0xFFFF else 1
        if units + size > maximum:
            chunks.append("".join(current))
            current, units = [], 0
        current.append(character)
        units += size
    if current:
        chunks.append("".join(current))
    return chunks

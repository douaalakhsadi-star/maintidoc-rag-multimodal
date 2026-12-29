"""Client HTTP partage de l'interface Web locale vers FastAPI."""

import httpx


class BackendError(Exception):
    pass


class BackendClient:
    def __init__(self, url, key, external_user_id):
        self.url = url.rstrip("/")
        self._key = key
        self.external_user_id = int(external_user_id)

    def post(self, path, **values):
        try:
            with httpx.Client(
                timeout=httpx.Timeout(3600, connect=10), trust_env=False
            ) as client:
                response = client.post(
                    self.url + path,
                    headers={"Authorization": "Bearer " + self._key},
                    json={"external_user_id": self.external_user_id, **values},
                )
            if response.status_code >= 400:
                messages = {
                    400: "Contenu invalide.",
                    401: "Client non authentifie.",
                    403: "Action ou document non autorise.",
                    409: "Cette action est incompatible avec l etat de la demande.",
                    413: "Fichier trop volumineux.",
                    422: "Requete invalide.",
                    429: "Trop de commandes. Reessayez dans une minute.",
                    503: "Service indisponible ou occupe. Verifiez PGVector et Ollama.",
                }
                raise BackendError(
                    messages.get(
                        response.status_code, "Le backend a refuse cette action."
                    )
                )
            return response.json()
        except httpx.HTTPError:
            raise BackendError(
                "Backend inaccessible. Relancez MaintiDoc avec son lanceur commun."
            ) from None

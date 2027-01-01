"""Acces documentaire partage par le Web et Telegram, via le RAG existant."""

import base64
import hashlib
import logging
import re
import tempfile
import unicodedata
from io import BytesIO
from pathlib import Path
from threading import Lock

from fastapi import Depends, HTTPException
from pydantic import Field

from maintidoc.api.backend import AccountRequest
from maintidoc.grounding import NO_EVIDENCE, parse_citations

logger = logging.getLogger("uvicorn.error")


class QuestionRequest(AccountRequest):
    document_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    question: str = Field(min_length=1, max_length=3000)


class PhotoRequest(QuestionRequest):
    image_base64: str = Field(min_length=4, max_length=7_000_000)


class ImportRequest(AccountRequest):
    filename: str = Field(min_length=1, max_length=160)
    pdf_base64: str = Field(min_length=8, max_length=42_000_000)


class BodyLimitMiddleware:
    """Borne les corps avant leur lecture par FastAPI."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)

        path = scope.get("path", "")

        limit = (
            43_000_000
            if path == "/documents/import"
            else 8_000_000
            if path == "/analyze"
            else 65_536
        )

        chunks, size = [], 0

        while True:
            message = await receive()

            if message["type"] == "http.disconnect":
                return

            chunk = message.get("body", b"")
            size += len(chunk)

            if size > limit:
                from starlette.responses import JSONResponse

                await JSONResponse(
                    {"detail": "Fichier ou requete trop volumineux."},
                    status_code=413,
                )(scope, receive, send)

                return

            chunks.append(chunk)

            if not message.get("more_body", False):
                break

        body = b"".join(chunks)
        delivered = False

        async def replay():
            nonlocal delivered

            if not delivered:
                delivered = True

                return {
                    "type": "http.request",
                    "body": body,
                    "more_body": False,
                }

            return await receive()

        await self.app(scope, replay, send)


def decode_file(value, maximum):
    """Décoder et contrôler la taille du fichier."""

    try:
        data = base64.b64decode(value, validate=True)

    except (ValueError, TypeError):
        raise ValueError("Encodage du fichier invalide.") from None

    if not data or len(data) > maximum:
        raise ValueError("Taille du fichier invalide.")

    return data


def simple_figure_number(question):
    """Détecter une demande simple concernant une figure."""

    normalized = "".join(
        char
        for char in unicodedata.normalize("NFKD", question.casefold())
        if not unicodedata.combining(char)
    )

    if re.search(
        r"\b(?:pourquoi|comment|explique\w*|detaille\w*|compare\w*|aussi|et)\b",
        normalized,
    ):
        return None

    match = re.search(
        r"\b(?:que represente|quelle est la legende de|quel est le titre de)"
        r"\s+(?:la\s+)?figure\s+(\d+)\b",
        normalized,
    )

    if match and 1 <= int(match.group(1)) <= 1000:
        return int(match.group(1))

    return None


def literal_caption_result(rows, number):
    """Extraction textuelle sans pretendre analyser le schema."""

    pattern = re.compile(
        r"^\s*Figure\s+" + str(number) + r"\s*[:.]\s*([^\r\n]+)",
        re.IGNORECASE | re.MULTILINE,
    )

    for row in rows:
        match = pattern.search(row.get("content", ""))
        page = row.get("metadata", {}).get("page")

        if match and type(page) is int and page > 0:
            return {
                "answer": (
                    "Legende de la figure "
                    + str(number)
                    + " : "
                    + match.group(1).strip()
                    + " — page "
                    + str(page)
                    + ". [S1]"
                ),
                "sources": [dict(row, label="S1")],
            }

    return {
        "answer": (
            "La legende demandee n a pas ete retrouvee dans le document autorise."
        ),
        "sources": [],
    }


class DocumentService:
    """Service de gestion des documents et des recherches RAG."""

    def __init__(self):
        self._store = None
        self._initialize_lock = Lock()
        self._work_lock = Lock()

    def store(self):
        with self._initialize_lock:
            if self._store is None:
                from maintidoc.store import Store

                store = Store()
                store.initialize()

                self._store = store

        return self._store

    def list_documents(self):
        return self.store().documents()

    def ask(self, question, document_id, photo=None):
        # Une inférence ou indexation à la fois.
        if not self._work_lock.acquire(blocking=False):
            logger.warning("Recherche refusee : traitement documentaire deja en cours.")

            raise HTTPException(
                status_code=503,
                detail="Traitement documentaire deja en cours.",
            )

        try:
            number = simple_figure_number(question) if photo is None else None

            if number is not None:
                rows = self.store().figure_caption(
                    document_id,
                    number,
                )

                return literal_caption_result(rows, number)

            from maintidoc.agent import ask

            return ask(
                question,
                document_id,
                self.store(),
                photo=photo,
            )

        finally:
            self._work_lock.release()

    def import_pdf(self, content, filename):
        """Importer et indexer un document PDF."""

        if not self._work_lock.acquire(blocking=False):
            logger.warning("Import refuse : traitement documentaire deja en cours.")

            raise HTTPException(
                status_code=503,
                detail="Traitement documentaire deja en cours.",
            )

        try:
            import pymupdf

            from maintidoc.config import DATA
            from maintidoc.ingest import ingest

            with pymupdf.open(
                stream=content,
                filetype="pdf",
            ) as pdf:
                if pdf.needs_pass or not 1 <= pdf.page_count <= 100:
                    raise ValueError("PDF chiffre, vide ou de plus de 100 pages.")

            document_id = hashlib.sha256(content).hexdigest()

            directory = DATA / document_id
            directory.mkdir(exist_ok=True)

            safe_name = Path(filename.replace("\\", "/")).name

            if not re.fullmatch(
                r"[\w .()\-]{1,150}\.pdf",
                safe_name,
                flags=re.IGNORECASE,
            ):
                safe_name = "document.pdf"

            path = directory / safe_name
            path.write_bytes(content)

            logger.info("Debut de l'import documentaire.")

            stats = ingest(path, self.store())

            logger.info("Import documentaire termine.")

            return {
                "id": document_id,
                "name": safe_name,
                "stats": stats,
            }

        finally:
            self._work_lock.release()


def safe_answer(result, document_id):
    """Vérifier les citations, les sources et les incertitudes."""

    answer = result.get("answer", "")
    rows = result.get("sources", [])

    # Gestion des informations absentes et des clarifications.
    # Seuls les messages prédéfinis peuvent être transmis
    # sans citation documentaire.
    if not rows and answer in NO_EVIDENCE:
        return {
            "answer": answer,
            "sources": [],
            "notice": "Aucune action de maintenance exécutée.",
        }

    # Vérification structurelle des citations.
    answer, labels = parse_citations(answer)

    allowed = {row.get("label") for row in rows}

    valid = bool(labels) and labels.issubset(allowed)

    # Vérification de la provenance des sources.
    for row in rows:
        valid = valid and str(row.get("id", "")).startswith(document_id + ":")

    # Refuser les réponses sans références valides.
    if not valid:
        return {
            "answer": (
                "Les documents autorises retrouves ne permettent pas "
                "de repondre avec des references verifiables."
            ),
            "sources": [],
            "notice": "Aucune action de maintenance executee.",
        }

    # Conserver uniquement les sources effectivement citées.
    sources = []

    for row in rows:
        if row["label"] not in labels:
            continue

        metadata = row.get("metadata", {})

        sources.append(
            {
                "id": row["id"],
                "label": row["label"],
                "content": row["content"],
                "metadata": {
                    key: metadata[key]
                    for key in (
                        "source",
                        "page",
                        "page_end",
                        "kind",
                        "strategy",
                    )
                    if key in metadata
                },
            }
        )

    return {
        "answer": answer,
        "sources": sources,
        "notice": (
            "References structurellement verifiees ; "
            "verifier le PDF original. Aucun diagnostic garanti."
        ),
    }


def add_document_routes(
    router,
    *,
    directory,
    identity,
    require_bridge,
    document_admins,
    service=None,
):
    """Déclaration des routes documentaires FastAPI."""

    service = service if service is not None else DocumentService()

    @router.post("/documents")
    def documents(
        body: AccountRequest,
        platform: str = Depends(require_bridge),
    ):
        """Afficher les documents autorisés."""

        identity(body, platform)

        allowed = set(
            directory.allowed_documents(
                body.external_user_id,
                platform=platform,
            )
        )

        if not allowed:
            return {"documents": []}

        try:
            rows = service.list_documents()

        except Exception:
            logger.exception("Echec de la consultation de l'index.")

            raise HTTPException(
                status_code=503,
                detail=(
                    "Index documentaire indisponible. Verifiez le service vectoriel."
                ),
            ) from None

        return {
            "documents": [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "stats": row["stats"],
                }
                for row in rows
                if row["id"] in allowed
            ]
        }

    def question(body, platform, photo=None):
        """Exécuter une recherche documentaire autorisée."""

        # Vérification des autorisations avant la recherche.
        directory.require_document(
            body.external_user_id,
            body.document_id,
            platform=platform,
        )

        try:
            result = service.ask(
                body.question,
                body.document_id,
                photo=photo,
            )

        except HTTPException:
            raise

        except Exception:
            logger.exception("Echec de la recherche documentaire.")

            raise HTTPException(
                status_code=503,
                detail=(
                    "Reponse documentaire indisponible. "
                    "Verifiez le service vectoriel et Ollama."
                ),
            ) from None

        # Vérification des droits après une inférence longue.
        directory.require_document(
            body.external_user_id,
            body.document_id,
            platform=platform,
        )

        # Validation des réponses et des incertitudes.
        return safe_answer(
            result,
            body.document_id,
        )

    @router.post("/ask")
    def ask(
        body: QuestionRequest,
        platform: str = Depends(require_bridge),
    ):
        """Traiter une question textuelle."""

        identity(body, platform)

        return question(body, platform)

    @router.post("/analyze")
    def analyze(
        body: PhotoRequest,
        platform: str = Depends(require_bridge),
    ):
        """Analyser une image fournie par l'utilisateur."""

        identity(body, platform)

        directory.require_document(
            body.external_user_id,
            body.document_id,
            platform=platform,
        )

        data = decode_file(
            body.image_base64,
            5 * 1024 * 1024,
        )

        try:
            from PIL import Image, ImageOps

            with Image.open(BytesIO(data)) as image:
                if (
                    image.format not in ("JPEG", "PNG")
                    or image.width * image.height > 16_000_000
                ):
                    raise ValueError("Format ou dimensions invalides.")

                image.verify()

            with tempfile.TemporaryDirectory(prefix="maintidoc_photo_") as temp:
                path = Path(temp) / "photo.png"

                with Image.open(BytesIO(data)) as image:
                    ImageOps.exif_transpose(image).convert("RGB").save(
                        path,
                        format="PNG",
                    )

                return question(
                    body,
                    platform,
                    photo=path,
                )

        except (OSError, Image.DecompressionBombError):
            raise ValueError("Image invalide.") from None

    @router.post("/documents/import")
    def import_pdf(
        body: ImportRequest,
        platform: str = Depends(require_bridge),
    ):
        """Importer un PDF avec contrôle des permissions."""

        user = identity(body, platform)

        # Import réservé aux administrateurs documentaires.
        if user.user_id not in document_admins:
            raise PermissionError("Import reserve aux administrateurs documentaires.")

        data = decode_file(
            body.pdf_base64,
            30 * 1024 * 1024,
        )

        if not data.startswith(b"%PDF-"):
            raise ValueError("PDF invalide.")

        try:
            result = service.import_pdf(
                data,
                body.filename,
            )

        except (ValueError, HTTPException):
            raise

        except Exception:
            logger.exception("Echec de l'indexation documentaire.")

            raise HTTPException(
                status_code=503,
                detail=(
                    "Indexation interrompue. Verifiez "
                    "le service vectoriel et les modeles."
                ),
            ) from None

        directory.resolve(
            body.external_user_id,
            platform=platform,
        )

        directory.grant_document(
            user.user_id,
            result["id"],
        )

        return result

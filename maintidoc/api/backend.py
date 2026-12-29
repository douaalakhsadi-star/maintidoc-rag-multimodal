"""Backend Telegram -> identites -> workflow LangGraph/MCP existant.

La cle de liaison authentifie le bot, qui est un composant de confiance.
Ne pas exposer cette cle a Telegram, aux utilisateurs ou au modele de langage.
Utiliser un seul worker ; le verrou serialise les mutations des workflows.
"""

import json
import os
import secrets
import time
from pathlib import Path
from threading import RLock

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StrictBool, StrictInt

from maintidoc.maintenance.client import MaintenanceController
from maintidoc.security.identities import IdentityDirectory


class AccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    external_user_id: StrictInt = Field(
        gt=0,
        lt=2**63,
        validation_alias=AliasChoices("external_user_id", "telegram_user_id"),
    )


class EquipmentRequest(AccountRequest):
    equipment_id: str = Field(min_length=2, max_length=80)


class DraftRequest(EquipmentRequest):
    request: str = Field(min_length=1, max_length=2500)


class ApprovalRequest(AccountRequest):
    review_id: str = Field(min_length=20, max_length=64)
    consent: StrictBool


def create_app(
    database,
    checkpoints,
    bridge_key,
    *,
    controller_factory=MaintenanceController,
    web_key=None,
    document_admins=(),
    document_service=None,
    messaging_platform="telegram",
    discord_guild_id=None,
):
    if messaging_platform not in ("telegram", "discord"):
        raise ValueError("Plateforme de messagerie invalide.")
    if messaging_platform == "discord" and (
        type(discord_guild_id) is not int or not 1 <= discord_guild_id < 2**63
    ):
        raise ValueError("Serveur Discord autorise requis.")
    if not isinstance(bridge_key, str) or not 32 <= len(bridge_key) <= 256:
        raise ValueError("Cle de liaison bot/backend requise : 32 a 256 caracteres.")
    if web_key is not None and (
        not isinstance(web_key, str)
        or not 32 <= len(web_key) <= 256
        or web_key == bridge_key
    ):
        raise ValueError("Cle Web distincte requise : 32 a 256 caracteres.")
    directory = IdentityDirectory(database)
    database = Path(database).resolve()
    checkpoints = Path(checkpoints).resolve()
    lock = RLock()
    with directory.authorization.connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS messaging_previews (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL, workflow_id TEXT NOT NULL,
                draft_json TEXT NOT NULL, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS messaging_rate_limits (
                user_id TEXT PRIMARY KEY, window INTEGER NOT NULL, calls INTEGER NOT NULL);
        """)
    app = FastAPI(
        title="MaintiDoc",
        version="0.4.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        # Ne pas renvoyer les entrees ou le contenu documentaire dans les erreurs.
        return JSONResponse(status_code=422, content={"detail": "Requete invalide."})

    @app.exception_handler(PermissionError)
    async def forbidden(request, error):
        return JSONResponse(
            status_code=403, content={"detail": "Action non autorisee."}
        )

    @app.exception_handler(ValueError)
    async def invalid_action(request, error):
        return JSONResponse(
            status_code=400, content={"detail": "Action ou contenu invalide."}
        )

    def require_bridge(
        authorization: str = Header(default=""),
        x_maintidoc_guild_id: str = Header(default=""),
    ):
        expected = ("Bearer " + bridge_key).encode("utf-8")
        if secrets.compare_digest(authorization.encode("utf-8"), expected):
            if messaging_platform == "discord" and x_maintidoc_guild_id != str(
                discord_guild_id
            ):
                raise HTTPException(
                    status_code=403, detail="Serveur Discord non autorise."
                )
            return messaging_platform
        if web_key is not None and secrets.compare_digest(
            authorization.encode("utf-8"), ("Bearer " + web_key).encode("utf-8")
        ):
            return "web"
        raise HTTPException(status_code=401, detail="Liaison client non authentifiee.")

    router = APIRouter(dependencies=[Depends(require_bridge)])

    def identity(body, platform):
        user = directory.resolve(body.external_user_id, platform=platform)
        # Limite persistante : au plus 30 commandes par fenetre fixe d'une minute.
        window = int(time.time() // 60)
        with directory.authorization.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM messaging_rate_limits WHERE user_id=?", (user.user_id,)
            ).fetchone()
            count = row["calls"] if row and row["window"] == window else 0
            if count >= 30:
                raise HTTPException(
                    status_code=429, detail="Limite de commandes atteinte."
                )
            conn.execute(
                "INSERT OR REPLACE INTO messaging_rate_limits VALUES (?,?,?)",
                (user.user_id, window, count + 1),
            )
        if (
            isinstance(body, EquipmentRequest)
            and body.equipment_id != user.equipment_id
        ):
            raise PermissionError("Equipement non autorise.")
        return user

    def controller(user):
        return controller_factory(database, checkpoints, user.credential)

    def preview(user, workflow_id, state):
        review_id = secrets.token_urlsafe(18)
        with directory.authorization.connect() as conn:
            conn.execute(
                "DELETE FROM messaging_previews WHERE expires<?", (time.time(),)
            )
            conn.execute(
                "INSERT INTO messaging_previews VALUES (?,?,?,?,?)",
                (
                    review_id,
                    user.user_id,
                    workflow_id,
                    json.dumps(state["draft"], ensure_ascii=False, sort_keys=True),
                    time.time() + 600,
                ),
            )
        return {
            "workflow_id": workflow_id,
            "review_id": review_id,
            "draft": state["draft"],
            "status": state["status"],
            "history": state["history"],
            "open_tickets": state["open_tickets"],
            "notice": "Donnees fictives. Relire le contenu exact avant approbation.",
        }

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "0.4.0", "environment": "DEMONSTRATION"}

    @router.post("/session")
    def session(body: AccountRequest, platform: str = Depends(require_bridge)):
        user = identity(body, platform)
        return {
            "user_id": user.user_id,
            "equipment_id": user.equipment_id,
            "can_create": user.can_create,
            "can_upload": user.user_id in document_admins,
            "document_ids": directory.allowed_documents(
                body.external_user_id, platform=platform
            ),
        }

    @router.post("/history")
    def history(body: EquipmentRequest, platform: str = Depends(require_bridge)):
        user = identity(body, platform)
        return controller(user).call(
            "get_equipment_history", {"equipment_id": body.equipment_id}
        )

    @router.post("/tickets")
    def tickets(body: EquipmentRequest, platform: str = Depends(require_bridge)):
        user = identity(body, platform)
        return controller(user).call(
            "get_open_tickets", {"equipment_id": body.equipment_id}
        )

    @router.post("/drafts")
    def drafts(body: DraftRequest, platform: str = Depends(require_bridge)):
        user = identity(body, platform)
        if not user.can_create:
            raise PermissionError("Droit de preparation requis.")
        with lock:
            client = controller(user)
            workflow_id = client.start(body.equipment_id, body.request)
            return preview(user, workflow_id, client.review(workflow_id))

    @router.post("/workflows/{workflow_id}/review")
    def review(
        workflow_id: str, body: AccountRequest, platform: str = Depends(require_bridge)
    ):
        user = identity(body, platform)
        with lock:
            return preview(user, workflow_id, controller(user).review(workflow_id))

    @router.post("/workflows/{workflow_id}/approve")
    def approve(
        workflow_id: str, body: ApprovalRequest, platform: str = Depends(require_bridge)
    ):
        user = identity(body, platform)
        if body.consent is not True or not user.can_create:
            raise PermissionError("Confirmation explicite et droit de creation requis.")
        with lock:
            with directory.authorization.connect() as conn:
                saved = conn.execute(
                    "SELECT * FROM messaging_previews WHERE id=?", (body.review_id,)
                ).fetchone()
            if (
                not saved
                or saved["user_id"] != user.user_id
                or saved["workflow_id"] != workflow_id
                or saved["expires"] < time.time()
            ):
                raise PermissionError(
                    "Relecture manquante, expiree ou autre proprietaire."
                )
            client = controller(user)
            state = client.review(workflow_id)
            if state["status"] == "rejected":
                raise HTTPException(
                    status_code=409, detail="Cette demande a ete annulee."
                )
            state = client.resume(
                workflow_id,
                approved=True,
                reviewed_draft=json.loads(saved["draft_json"]),
            )
            return {
                "workflow_id": workflow_id,
                "status": state["status"],
                "ticket": state["ticket"],
            }

    @router.post("/workflows/{workflow_id}/cancel")
    def cancel(
        workflow_id: str, body: AccountRequest, platform: str = Depends(require_bridge)
    ):
        user = identity(body, platform)
        with lock:
            client = controller(user)
            state = client.review(workflow_id)
            if state["status"] == "created_demo":
                raise HTTPException(
                    status_code=409,
                    detail="Ticket deja cree ; annulation impossible ici.",
                )
            state = client.resume(
                workflow_id, approved=False, reviewed_draft=state["draft"]
            )
            return {
                "workflow_id": workflow_id,
                "status": state["status"],
                "ticket_created": False,
            }

    from maintidoc.api.documents import BodyLimitMiddleware, add_document_routes

    app.add_middleware(BodyLimitMiddleware)
    add_document_routes(
        router,
        directory=directory,
        identity=identity,
        require_bridge=require_bridge,
        document_admins=set(document_admins),
        service=document_service,
    )
    app.include_router(router)
    return app


def app_factory():
    from dotenv import load_dotenv

    root = Path(__file__).resolve().parents[2]
    load_dotenv(root / ".env")
    data = Path(os.environ.get("MAINTIDOC_ETAPE4_DATA", str(root / "data" / "etape4")))
    return create_app(
        data / "maintenance.sqlite3",
        data / "checkpoints.sqlite3",
        os.environ.get("MAINTIDOC_BOT_BACKEND_KEY", ""),
        web_key=os.environ.get("MAINTIDOC_WEB_BACKEND_KEY") or None,
        document_admins=tuple(
            filter(None, os.environ.get("MAINTIDOC_DOCUMENT_ADMINS", "").split(","))
        ),
        messaging_platform=os.environ.get("MAINTIDOC_MESSAGING_PLATFORM", "telegram"),
        discord_guild_id=int(os.environ["MAINTIDOC_DISCORD_GUILD_ID"])
        if os.environ.get("MAINTIDOC_DISCORD_GUILD_ID")
        else None,
    )

"""Bot Discord avec commandes slash, sans lecture generale des messages."""

import base64
import json
import os
from pathlib import Path

import discord
from discord import app_commands

from maintidoc.messaging.discord_backend import (
    BotBackendError,
    DiscordBackend,
    choose_document,
    text_chunks,
    workflow_path,
)


async def send_text(interaction, text, *, view=None):
    # Aucune mention active, aucun apercu de lien issu d'un document non fiable.
    # Decouper avant echappement evite de separer un antislash de son caractere.
    # 900 unites brutes donnent au plus 1800 unites apres echappement Markdown.
    chunks = [
        discord.utils.escape_markdown(chunk) for chunk in text_chunks(text, maximum=900)
    ]
    for index, chunk in enumerate(chunks):
        options = {
            "ephemeral": True,
            "allowed_mentions": discord.AllowedMentions.none(),
            "suppress_embeds": True,
        }
        if view is not None and index == len(chunks) - 1:
            options["view"] = view
        await interaction.followup.send(chunk, **options)


async def begin(interaction, guild_id):
    if interaction.guild_id != guild_id:
        await interaction.response.send_message("Serveur non autorise.", ephemeral=True)
        return False
    await interaction.response.defer(ephemeral=True, thinking=True)
    return True


def format_answer(result):
    text = result["answer"]
    if len(text) > 6000:
        text = text[:6000] + "\n[Reponse tronquee : consulter l interface Web.]"
    text += "\n\nSources :"
    for source in result.get("sources", []):
        metadata = source["metadata"]
        text += "\n[" + source["label"] + "] " + str(metadata.get("source", "PDF"))
        text += " — page " + str(metadata.get("page", "?"))
    text += "\n" + result.get("notice", "")
    return text


class ApprovalView(discord.ui.View):
    def __init__(self, gateway, owner_id, preview):
        super().__init__(timeout=600)
        self.gateway = gateway
        self.owner_id = owner_id
        self.preview = preview

    async def interaction_check(self, interaction):
        if (
            interaction.user.id != self.owner_id
            or interaction.guild_id != self.gateway.guild_id
        ):
            await interaction.response.send_message(
                "Cette demande ne vous appartient pas.", ephemeral=True
            )
            return False
        return True

    async def decide(self, interaction, approved):
        # Recontrole aussi ici : les tests et tout appel direct passent par ce garde.
        if not await self.interaction_check(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            path = workflow_path(self.preview["workflow_id"])
            if approved:
                result = await self.gateway.post(
                    interaction.user.id,
                    path + "/approve",
                    review_id=self.preview["review_id"],
                    consent=True,
                )
                text = "Ticket de demonstration confirme : " + result["ticket"]["id"]
                text += "\nValidateur : " + result["ticket"]["approved_by"]
            else:
                await self.gateway.post(interaction.user.id, path + "/cancel")
                text = "Demande annulee. Aucun ticket cree pour ce workflow."
            for child in self.children:
                child.disabled = True
            await send_text(interaction, text)
            if interaction.message is not None:
                try:
                    await interaction.message.edit(view=self)
                except discord.HTTPException:
                    pass  # La decision serveur est conservee ; /approve permet une relecture.
        except (BotBackendError, ValueError) as error:
            await send_text(
                interaction,
                str(error)
                + "\nUtilisez /approve avec le workflow pour relire a nouveau.",
            )

    @discord.ui.button(
        label="J ai relu : confirmer le ticket demo", style=discord.ButtonStyle.success
    )
    async def approve_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await self.decide(interaction, True)

    @discord.ui.button(label="Annuler", style=discord.ButtonStyle.secondary)
    async def cancel_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await self.decide(interaction, False)


async def show_preview(interaction, gateway, preview):
    draft = preview["draft"]
    text = (
        "DEMONSTRATION — contenu exact a relire\nWorkflow : " + preview["workflow_id"]
    )
    text += "\nEquipement : " + draft["equipment_id"] + "\nTitre : " + draft["title"]
    text += "\n\n" + draft["description"]
    status = preview["status"]
    view = None
    if status == "created_demo":
        text += "\n\nCe workflow a deja cree son ticket."
    elif status == "rejected":
        text += "\n\nCette demande a ete annulee."
    else:
        text += "\n\nAucun ticket cree. Relisez tout le contenu avant de confirmer."
        view = ApprovalView(gateway, interaction.user.id, preview)
    # Le bouton n'est envoye qu'avec le dernier fragment du contenu integral.
    await send_text(interaction, text, view=view)


def build_client(gateway):
    class MaintiDocClient(discord.Client):
        def __init__(self):
            intents = discord.Intents.none()
            intents.guilds = True
            super().__init__(
                intents=intents, allowed_mentions=discord.AllowedMentions.none()
            )
            self.tree = app_commands.CommandTree(self)

        async def setup_hook(self):
            guild = discord.Object(id=gateway.guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            print(
                "Commandes MaintiDoc synchronisees sur le serveur autorise.", flush=True
            )

        async def on_ready(self):
            print(
                "Bot MaintiDoc connecte. Utilisez /start dans le serveur.", flush=True
            )

    bot = MaintiDocClient()

    async def run(interaction, action):
        if not await begin(interaction, gateway.guild_id):
            return
        try:
            await action()
        except (BotBackendError, ValueError) as error:
            await send_text(interaction, str(error))
        except discord.HTTPException:
            await send_text(
                interaction,
                "Echec de transfert Discord. Reessayez ; une approbation ne doit pas etre supposee reussie.",
            )

    async def selected_document(interaction, selection):
        result = await gateway.post(interaction.user.id, "/documents")
        return choose_document(result["documents"], selection)

    @bot.tree.command(
        name="start",
        description="Verifier la session MaintiDoc et afficher les commandes",
    )
    async def start(interaction: discord.Interaction):
        async def action():
            own_ids = "\nVotre identifiant Discord : " + str(interaction.user.id)
            own_ids += "\nServeur : " + str(interaction.guild_id)
            try:
                session = await gateway.post(interaction.user.id, "/session")
            except BotBackendError as error:
                if error.status != 403:
                    raise
                await send_text(
                    interaction,
                    "Compte non associe. Demandez a l administrateur de vous autoriser."
                    + own_ids,
                )
                return
            await send_text(
                interaction,
                "Session MaintiDoc : "
                + session["user_id"]
                + own_ids
                + "\n/documents /ask /analyze /history /tickets /create_ticket /approve /cancel"
                + "\nDonnees de maintenance fictives. Aucun pilotage de machine.",
            )

        await run(interaction, action)

    @bot.tree.command(
        name="documents", description="Lister uniquement vos PDF autorises"
    )
    async def documents(interaction: discord.Interaction):
        async def action():
            result = await gateway.post(interaction.user.id, "/documents")
            text = "\n".join(
                row["id"][:12] + " — " + row["name"] for row in result["documents"]
            )
            await send_text(interaction, text or "Aucun PDF autorise.")

        await run(interaction, action)

    @bot.tree.command(name="ask", description="Poser une question sur un PDF autorise")
    async def ask(
        interaction: discord.Interaction, question: str, document: str | None = None
    ):
        async def action():
            if not 1 <= len(question.strip()) <= 3000:
                raise ValueError("Question requise, 3000 caracteres maximum.")
            document_id = await selected_document(interaction, document)
            result = await gateway.post(
                interaction.user.id, "/ask", document_id=document_id, question=question
            )
            await send_text(interaction, format_answer(result))

        await run(interaction, action)

    @bot.tree.command(
        name="analyze",
        description="Rechercher les sources d une photo dans un PDF autorise",
    )
    async def analyze(
        interaction: discord.Interaction,
        photo: discord.Attachment,
        question: str = "A quelle figure cette image correspond-elle ? Cite la page et les incertitudes.",
        document: str | None = None,
    ):
        async def action():
            if (
                not 1 <= len(question.strip()) <= 3000
                or not 0 < photo.size <= 5 * 1024 * 1024
            ):
                raise ValueError("Question requise et photo de 5 Mo maximum.")
            if photo.content_type not in (None, "image/png", "image/jpeg"):
                raise ValueError("Envoyez une photo JPEG ou PNG.")
            document_id = await selected_document(interaction, document)
            content = await photo.read()
            if len(content) > 5 * 1024 * 1024:
                raise ValueError("Photo trop volumineuse.")
            result = await gateway.post(
                interaction.user.id,
                "/analyze",
                document_id=document_id,
                question=question,
                image_base64=base64.b64encode(content).decode("ascii"),
            )
            await send_text(interaction, format_answer(result))

        await run(interaction, action)

    @bot.tree.command(
        name="history", description="Consulter l historique fictif de votre equipement"
    )
    async def history(
        interaction: discord.Interaction, equipement: str = "POMPE-DEMO-01"
    ):
        async def action():
            result = await gateway.post(
                interaction.user.id, "/history", equipment_id=equipement
            )
            text = "Historique fictif — " + equipement
            for row in result["interventions"]:
                text += (
                    "\n\n["
                    + row["id"]
                    + "] "
                    + row["date"]
                    + "\n"
                    + row["description"]
                    + "\n"
                    + row["outcome"]
                )
            await send_text(interaction, text)

        await run(interaction, action)

    @bot.tree.command(
        name="tickets", description="Consulter les tickets de demonstration ouverts"
    )
    async def tickets(
        interaction: discord.Interaction, equipement: str = "POMPE-DEMO-01"
    ):
        async def action():
            result = await gateway.post(
                interaction.user.id, "/tickets", equipment_id=equipement
            )
            text = "Tickets fictifs ouverts — " + equipement
            for row in result["tickets"][:10]:
                text += (
                    "\n\n"
                    + row["id"]
                    + "\n"
                    + row["title"]
                    + "\nStatut : "
                    + row["status"]
                )
            if not result["tickets"]:
                text += "\nAucun ticket ouvert."
            if len(result["tickets"]) > 10:
                text += "\nAffichage limite aux 10 premiers tickets."
            await send_text(interaction, text)

        await run(interaction, action)

    @bot.tree.command(
        name="create_ticket",
        description="Preparer un brouillon ; aucune creation avant confirmation",
    )
    async def create_ticket(
        interaction: discord.Interaction,
        signalement: str,
        equipement: str = "POMPE-DEMO-01",
    ):
        async def action():
            if not 1 <= len(signalement.strip()) <= 2500:
                raise ValueError("Signalement requis, 2500 caracteres maximum.")
            preview = await gateway.post(
                interaction.user.id,
                "/drafts",
                equipment_id=equipement,
                request=signalement,
            )
            await show_preview(interaction, gateway, preview)

        await run(interaction, action)

    @bot.tree.command(
        name="approve",
        description="Relire un workflow puis confirmer son contenu exact avec un bouton",
    )
    async def approve(interaction: discord.Interaction, workflow: str):
        async def action():
            preview = await gateway.post(
                interaction.user.id, workflow_path(workflow) + "/review"
            )
            await show_preview(interaction, gateway, preview)

        await run(interaction, action)

    @bot.tree.command(
        name="cancel",
        description="Annuler votre workflow en attente sans creer de ticket",
    )
    async def cancel(interaction: discord.Interaction, workflow: str):
        async def action():
            await gateway.post(interaction.user.id, workflow_path(workflow) + "/cancel")
            await send_text(
                interaction, "Demande annulee. Aucun ticket cree pour ce workflow."
            )

        await run(interaction, action)

    async def command_error(interaction, error):
        # Ne pas journaliser les prompts, photos, jetons ou details de requete.
        print("Erreur de commande Discord : " + type(error).__name__, flush=True)
        text = "La commande n a pas abouti. Aucune creation de ticket ne doit etre supposee reussie."
        if interaction.response.is_done():
            await send_text(interaction, text)
        else:
            await interaction.response.send_message(text, ephemeral=True)

    bot.tree.on_error = command_error
    return bot


def main():
    from dotenv import load_dotenv

    root = Path(__file__).resolve().parent
    load_dotenv(root / ".env")
    data = Path(os.environ.get("MAINTIDOC_ETAPE4_DATA", str(root / "data" / "etape4")))
    settings = json.loads((data / "web_session.json").read_text(encoding="utf-8"))
    private = json.loads((data / "discord_secret.json").read_text(encoding="utf-8"))
    if settings.get("messaging_platform") != "discord":
        raise SystemExit("Configurez Discord avant de lancer le bot.")
    gateway = DiscordBackend(
        os.environ.get("MAINTIDOC_BACKEND_URL", "http://127.0.0.1:8004"),
        settings["bot_key"],
        settings["discord_guild_id"],
    )
    bot = build_client(gateway)
    try:
        bot.run(private["token"], log_handler=None)
    except discord.LoginFailure:
        raise SystemExit(
            "Jeton Discord refuse. Relancez la configuration locale."
        ) from None


if __name__ == "__main__":
    main()

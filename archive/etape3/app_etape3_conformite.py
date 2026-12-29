"""Interface de validation du parcours LangGraph/MCP pour un operateur local."""

import json
import os
from copy import deepcopy
from pathlib import Path

import streamlit as st

from maintidoc.maintenance.client import MaintenanceController

st.set_page_config(page_title="MaintiDoc | Approbation controlee", layout="wide")
st.title("MaintiDoc — maintenance avec approbation")
st.caption(
    "Demonstration locale : donnees fictives, aucun equipement ni GMAO reelle connecte."
)
st.session_state.setdefault("controlled_workflow", None)
st.session_state.setdefault("reviewed_draft", None)
root = Path(__file__).resolve().parents[2]
key = os.environ.get("MAINTIDOC_ETAPE3_USER_KEY")
if not key:
    st.error("Ouvrez cette demonstration avec le lanceur local fourni.")
    st.stop()
controller = MaintenanceController(
    root / "data" / "maintenance_etape3.sqlite3",
    root / "data" / "maintidoc.maintenance.workflow.sqlite3",
    key,
)
try:
    user_id = controller.authorization.identity(key, "POMPE-DEMO-01")
except PermissionError:
    st.error("Session locale non autorisee.")
    st.stop()
st.sidebar.text("Operateur local : " + user_id)
st.sidebar.caption(
    "Session attribuee par le lanceur local. Usage sur ce PC uniquement ; pas de connexion web multiutilisateur."
)

with st.sidebar.form("restore_workflow"):
    previous_id = st.text_input("Identifiant du workflow a reprendre")
    restore = st.form_submit_button("Charger le workflow")
if restore:
    try:
        restored = controller.review(previous_id.strip())
        st.session_state.controlled_workflow = previous_id.strip()
        st.session_state.reviewed_draft = deepcopy(restored["draft"])
    except (ValueError, PermissionError):
        st.error("Workflow introuvable ou appartenant a un autre operateur.")

with st.form("new_report"):
    request = st.text_area(
        "Signalement pour POMPE-DEMO-01",
        placeholder="Je signale de nouvelles vibrations. Controle par un technicien demande.",
        max_chars=2500,
    )
    submit = st.form_submit_button("Consulter et preparer un brouillon")
if submit:
    try:
        with st.spinner("Consultation de l historique et des tickets ouverts…"):
            workflow_id = controller.start("POMPE-DEMO-01", request)
            state = controller.review(workflow_id)
        st.session_state.controlled_workflow = workflow_id
        st.session_state.reviewed_draft = deepcopy(state["draft"])
    except (ValueError, PermissionError):
        st.error("Preparation refusee. Verifiez le signalement et les autorisations.")

workflow_id = st.session_state.controlled_workflow
if workflow_id:
    try:
        state = controller.review(workflow_id)
    except (ValueError, PermissionError):
        st.error("Impossible de consulter ce workflow.")
        st.stop()
    st.text("Workflow : " + workflow_id)
    st.caption(
        "Conservez cet identifiant pour reprendre apres fermeture ou redemarrage."
    )
    with st.expander("Historique fictif consulte et tickets deja ouverts"):
        st.json({"history": state["history"], "open_tickets": state["open_tickets"]})
    st.subheader("Contenu exact a relire")
    reviewed = st.session_state.reviewed_draft
    if reviewed != state["draft"]:
        st.warning("Le contenu a change. Rechargez le workflow avant de confirmer.")
        st.stop()
    st.text("Equipement : " + reviewed["equipment_id"])
    st.text("Titre : " + reviewed["title"])
    st.text(reviewed["description"])
    if state["status"] == "created_demo":
        st.success(
            "Ticket de demonstration confirme. Une nouvelle soumission ne cree pas de doublon."
        )
        st.json(state["ticket"])
        st.download_button(
            "Telecharger le ticket de demonstration",
            json.dumps(state["ticket"], ensure_ascii=False, indent=2),
            file_name="ticket_etape3_conformite.json",
            mime="application/json",
        )
    elif state["status"] == "rejected":
        st.info("Brouillon refuse. Aucun ticket cree pour ce workflow.")
    else:
        st.info("Workflow en attente : aucun ticket cree pour cette demande.")
        with st.form("human_approval_" + workflow_id):
            consent = st.checkbox(
                "J ai relu ce contenu exact et je confirme la creation du ticket de demonstration."
            )
            approve = st.form_submit_button("Confirmer la creation", type="primary")
            reject = st.form_submit_button("Refuser le brouillon")
        if approve or reject:
            if approve and consent is not True:
                st.warning("La confirmation explicite est requise.")
            else:
                try:
                    with st.spinner("Verification de l approbation cote serveur…"):
                        controller.resume(
                            workflow_id,
                            approved=not reject,
                            reviewed_draft=deepcopy(reviewed),
                        )
                    st.rerun()
                except (ValueError, PermissionError):
                    st.error(
                        "Validation refusee. Rechargez le workflow et relisez le contenu."
                    )

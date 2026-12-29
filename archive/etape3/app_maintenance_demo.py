"""Interface locale de test de l'etape 3, distincte du RAG documentaire."""

import asyncio
import json
import sqlite3

import streamlit as st

from archive.etape3.agent_mcp_maintenance import ask_maintenance
from archive.etape3.validation_tickets_demo import approve, fingerprint, get_draft

st.set_page_config(page_title="MaintiDoc | Maintenance demo", layout="wide")
st.title("Maintenance — démonstration")
st.caption(
    "Historique fictif et tickets locaux de démonstration. Aucun équipement ni GMAO réelle connecté."
)
st.info(
    "Demandez l’historique de POMPE-DEMO-01 ou la préparation d’un brouillon. Relisez son contenu avant toute validation."
)
st.session_state.setdefault("maintenance_results", [])
st.session_state.setdefault("maintenance_tickets", {})

question = st.chat_input("Exemple : consulte l’historique de POMPE-DEMO-01")
if question:
    try:
        with st.spinner("Consultation des outils MCP…"):
            result = asyncio.run(ask_maintenance(question))
        st.session_state.maintenance_results.append(
            {"question": question, "result": result}
        )
    except Exception as error:  # noqa: BLE001 - Frontiere UI : afficher les echecs des services externes.
        st.error(
            "La consultation MCP n’a pas abouti. Aucun ticket n’a été confirmé par cette demande."
        )
        st.exception(error)

draft_ids = set()
for item in st.session_state.maintenance_results:
    with st.chat_message("user"):
        st.write(item["question"])
    with st.chat_message("assistant"):
        st.write(item["result"]["answer"])
        with st.expander("Résultats des outils MCP"):
            st.json(item["result"]["trace"])
        for draft in item["result"]["drafts"]:
            draft_ids.add(draft["draft_id"])

for draft_id in sorted(draft_ids):
    try:
        draft = get_draft(draft_id)
    except (ValueError, sqlite3.Error) as error:
        st.error(str(error))
        continue
    with st.container(border=True):
        st.subheader("Brouillon enregistré à relire")
        st.text("Identifiant : " + draft["id"])
        st.text("Équipement : " + draft["equipment_id"])
        st.text("Titre : " + draft["title"])
        st.text(draft["description"])
        st.text("Priorité : " + draft["priority"])
        # Empreinte des valeurs affichees ; aucune confiance dans le resume libre du LLM.
        digest = fingerprint(draft)
        if draft["status"] == "approved_demo":
            ticket = st.session_state.maintenance_tickets.get(draft_id)
            st.success("Ticket de démonstration déjà confirmé.")
            if ticket:
                st.json(ticket)
            continue
        st.caption(
            "Validation locale de démonstration : le nom saisi n’est pas une authentification."
        )
        with st.form("approval_" + draft_id + "_" + digest):
            name = st.text_input("Nom du validateur", max_chars=100)
            consent = st.checkbox(
                "J’ai relu ce brouillon et je confirme la création du ticket de démonstration."
            )
            submitted = st.form_submit_button("Confirmer le ticket de démonstration")
        if submitted:
            if draft_id not in draft_ids:
                st.error("Brouillon absent de cette session.")
            else:
                try:
                    ticket = approve(draft_id, digest, name, consent=consent)
                    st.session_state.maintenance_tickets[draft_id] = ticket
                    st.rerun()
                except (ValueError, sqlite3.Error) as error:
                    st.error(str(error))

if st.session_state.maintenance_tickets:
    st.download_button(
        "Télécharger les tickets de démonstration de cette session",
        data=json.dumps(
            list(st.session_state.maintenance_tickets.values()),
            ensure_ascii=False,
            indent=2,
        ),
        file_name="tickets_demonstration.json",
        mime="application/json",
    )

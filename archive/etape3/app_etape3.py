"""Interface locale de test de l'etape 3, distincte du RAG documentaire."""

import asyncio
import json
import sqlite3

import streamlit as st

from archive.etape3.agent_etape3 import ask_combined
from archive.etape3.validation_tickets_demo import approve, fingerprint, get_draft

st.set_page_config(page_title="MaintiDoc | Maintenance demo", layout="wide")
st.title("MaintiDoc — documents et maintenance")
st.caption(
    "Historique fictif et tickets locaux de démonstration. Aucun équipement ni GMAO réelle connecté."
)
st.info(
    "Demandez l’historique de POMPE-DEMO-01 ou la préparation d’un brouillon. Relisez son contenu avant toute validation."
)
st.session_state.setdefault("maintenance_results", [])
st.session_state.setdefault("maintenance_tickets", {})

documents = []
store = None
with st.sidebar:
    st.header("Document de reference")
    try:
        from maintidoc.store import Store

        store = Store()
        store.initialize()
        documents = store.documents()
    except Exception as error:  # noqa: BLE001 - Frontiere UI : afficher les echecs des services externes.
        st.warning("Index documentaire indisponible. Le mode MCP reste accessible.")
        with st.expander("Detail de connexion"):
            st.text(str(error))
    chosen = st.selectbox(
        "PDF a consulter",
        [None] + documents,
        format_func=lambda d: "Aucun PDF — MCP uniquement" if d is None else d["name"],
    )
    allow_draft = st.checkbox(
        "Autoriser la preparation de brouillons pour cette demande", value=False
    )
    st.caption("La creation du ticket exige toujours une confirmation separee.")
question = st.chat_input(
    "Question sur le PDF, historique de POMPE-DEMO-01 ou demande combinee"
)
if question:
    try:
        with st.spinner("Consultation des outils MCP…"):
            result = asyncio.run(
                ask_combined(
                    question,
                    chosen["id"] if chosen else None,
                    store,
                    allow_draft=allow_draft,
                )
            )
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
        for doc_result in item["result"].get("document_results", []):
            with st.expander(
                "Resultat documentaire [" + doc_result["citation"] + "]", expanded=True
            ):
                st.write(doc_result["answer"])
                for source in doc_result["sources"]:
                    meta = source["metadata"]
                    st.text(
                        "["
                        + source["label"]
                        + "] "
                        + str(meta.get("source", ""))
                        + " — page "
                        + str(meta.get("page", "?"))
                    )
                    st.write(source["content"])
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

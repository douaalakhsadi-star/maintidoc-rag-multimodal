"""Interface unique MaintiDoc : documents, photos et maintenance via FastAPI."""

import base64
import json
import os

import streamlit as st

from maintidoc.web.backend_client import BackendClient, BackendError

st.set_page_config(page_title="MaintiDoc", layout="wide")
st.title("MaintiDoc")
st.caption(
    "Documents, photographies et maintenance. Donnees de maintenance fictives ; aucun pilotage de machine."
)
for name, value in (
    ("unified_identity", None),
    ("unified_documents", None),
    ("unified_answers", []),
    ("unified_preview", None),
    ("unified_ticket", None),
):
    st.session_state.setdefault(name, value)
key = os.environ.get("MAINTIDOC_WEB_BACKEND_KEY")
external_id = os.environ.get("MAINTIDOC_WEB_USER_ID")
if not key or not external_id:
    st.error("Ouvrez MaintiDoc avec lancer_maintidoc.py.")
    st.stop()
client = BackendClient(
    os.environ.get("MAINTIDOC_BACKEND_URL", "http://127.0.0.1:8004"), key, external_id
)
try:
    if st.session_state.unified_identity is None:
        st.session_state.unified_identity = client.post("/session")
except BackendError as error:
    st.error(str(error))
    st.stop()
identity = st.session_state.unified_identity
st.sidebar.text("Operateur local : " + identity["user_id"])
st.sidebar.caption(
    "Session attribuee localement. Pas de connexion Web multiutilisateur."
)
page = st.segmented_control(
    "Espace",
    ["Documents et photos", "Maintenance"],
    default="Documents et photos",
    key="unified_space",
)

if page == "Documents et photos":
    with st.sidebar:
        st.header("Bibliotheque documentaire")
        if identity.get("can_upload"):
            with st.form("import_document"):
                uploaded = st.file_uploader(
                    "Importer un PDF (30 Mo, 100 pages maximum)", type=["pdf"]
                )
                index = st.form_submit_button("Indexer le PDF")
            if index:
                if uploaded is None or len(uploaded.getvalue()) > 30 * 1024 * 1024:
                    st.warning("Selectionnez un PDF de 30 Mo maximum.")
                else:
                    try:
                        with st.spinner(
                            "Indexation du PDF ; le premier traitement peut prendre plusieurs minutes…"
                        ):
                            result = client.post(
                                "/documents/import",
                                filename=uploaded.name,
                                pdf_base64=base64.b64encode(uploaded.getvalue()).decode(
                                    "ascii"
                                ),
                            )
                        st.session_state.unified_documents = None
                        st.success(
                            "PDF indexe : "
                            + str(result["stats"]["chunks"])
                            + " fragments."
                        )
                    except BackendError as error:
                        st.error(str(error))
        else:
            st.caption("L import PDF est reserve a l administrateur documentaire.")
        refresh = st.button("Actualiser la bibliotheque")
    if st.session_state.unified_documents is None or refresh:
        try:
            st.session_state.unified_documents = client.post("/documents")["documents"]
        except BackendError as error:
            st.warning(str(error))
            st.session_state.unified_documents = []
    documents = st.session_state.unified_documents
    if not documents:
        st.info(
            "Importez un PDF ou demandez un acces a un document existant. La maintenance reste accessible."
        )
    else:
        selected = st.selectbox(
            "PDF a consulter",
            documents,
            format_func=lambda row: row["name"],
            key="unified_selected_document",
        )
        stats = selected["stats"]
        st.caption(
            str(stats.get("pages", "?"))
            + " pages · "
            + str(stats.get("chunks", "?"))
            + " fragments"
        )
        with st.form("document_question"):
            question = st.text_area(
                "Question documentaire",
                placeholder="Que represente la figure 1 ?",
                max_chars=3000,
            )
            photo = st.file_uploader(
                "Photo de reference facultative (JPEG ou PNG, 5 Mo maximum)",
                type=["jpg", "jpeg", "png"],
            )
            ask = st.form_submit_button(
                "Rechercher une reponse sourcee", type="primary"
            )
        if ask:
            if not question.strip():
                st.warning("Saisissez une question.")
            elif photo is not None and len(photo.getvalue()) > 5 * 1024 * 1024:
                st.warning("La photo doit faire 5 Mo maximum.")
            else:
                try:
                    args = {"document_id": selected["id"], "question": question}
                    path = "/ask"
                    if photo is not None:
                        args["image_base64"] = base64.b64encode(
                            photo.getvalue()
                        ).decode("ascii")
                        path = "/analyze"
                    with st.spinner("Recherche dans le document autorise…"):
                        result = client.post(path, **args)
                    st.session_state.unified_answers.append(
                        {
                            "document_id": selected["id"],
                            "question": question,
                            "result": result,
                        }
                    )
                    st.session_state.unified_answers = st.session_state.unified_answers[
                        -8:
                    ]
                except BackendError as error:
                    st.error(str(error))
        for item in st.session_state.unified_answers:
            if item["document_id"] != selected["id"]:
                continue
            with st.chat_message("user"):
                st.text(item["question"])
            with st.chat_message("assistant"):
                st.markdown(item["result"]["answer"])
                st.caption(item["result"].get("notice", ""))
                with st.expander("Verifier les sources", expanded=True):
                    for source in item["result"]["sources"]:
                        meta = source["metadata"]
                        st.text(
                            "["
                            + source["label"]
                            + "] "
                            + str(meta.get("source", "PDF"))
                            + " — page "
                            + str(meta.get("page", "?"))
                        )
                        st.text(source["content"])

elif page == "Maintenance":
    equipment = identity["equipment_id"]
    st.subheader("Maintenance — " + equipment)
    st.info(
        "Historique et tickets de demonstration. Une creation exige une confirmation distincte."
    )
    with st.container(horizontal=True):
        history = st.button("Consulter l historique")
        tickets = st.button("Consulter les tickets ouverts")
    if history or tickets:
        try:
            result = client.post(
                "/history" if history else "/tickets", equipment_id=equipment
            )
            st.json(result)
        except BackendError as error:
            st.error(str(error))
    with st.form("maintenance_request"):
        report = st.text_area(
            "Signalement",
            placeholder="Nouvelles vibrations ; controle par un technicien demande.",
            max_chars=2500,
        )
        prepare = st.form_submit_button(
            "Consulter et preparer un brouillon", disabled=not identity["can_create"]
        )
    if prepare:
        try:
            with st.spinner("Consultation MCP et preparation…"):
                st.session_state.unified_preview = client.post(
                    "/drafts", equipment_id=equipment, request=report
                )
                st.session_state.unified_ticket = None
        except BackendError as error:
            st.error(str(error))
    with st.form("restore_maintenance"):
        workflow_id = st.text_input("Identifiant du workflow a reprendre")
        restore = st.form_submit_button("Charger le workflow")
    if restore:
        if not workflow_id.isalnum() or len(workflow_id) != 32:
            st.warning("Identifiant de workflow invalide.")
        else:
            try:
                st.session_state.unified_preview = client.post(
                    "/workflows/" + workflow_id + "/review"
                )
                st.session_state.unified_ticket = None
            except BackendError as error:
                st.error(str(error))
    preview = st.session_state.unified_preview
    if preview:
        st.text("Workflow : " + preview["workflow_id"])
        st.subheader("Contenu exact a relire")
        st.text(preview["draft"]["title"])
        st.text(preview["draft"]["description"])
        with st.expander("Historique et tickets consultes"):
            st.json(
                {"history": preview["history"], "open_tickets": preview["open_tickets"]}
            )
        if preview["status"] == "rejected":
            st.info("Brouillon refuse. Aucun ticket cree pour ce workflow.")
        elif preview["status"] == "created_demo":
            st.success("Ticket de demonstration confirme.")
        else:
            st.info("En attente d approbation. Aucun ticket cree pour cette demande.")
            with st.form("approve_" + preview["review_id"]):
                consent = st.checkbox(
                    "J ai relu ce contenu exact et je confirme la creation du ticket de demonstration."
                )
                approve = st.form_submit_button("Confirmer la creation", type="primary")
                cancel = st.form_submit_button("Refuser le brouillon")
            if approve or cancel:
                if approve and not consent:
                    st.warning("La confirmation explicite est requise.")
                else:
                    try:
                        path = "/workflows/" + preview["workflow_id"]
                        if cancel:
                            result = client.post(path + "/cancel")
                        else:
                            result = client.post(
                                path + "/approve",
                                review_id=preview["review_id"],
                                consent=True,
                            )
                        preview["status"] = result["status"]
                        st.session_state.unified_ticket = result.get("ticket")
                        st.rerun()
                    except BackendError as error:
                        st.error(
                            str(error)
                            + " Rechargez le workflow si la relecture a expire."
                        )
    if st.session_state.unified_ticket:
        st.json(st.session_state.unified_ticket)
        st.download_button(
            "Telecharger le ticket de demonstration",
            json.dumps(st.session_state.unified_ticket, ensure_ascii=False, indent=2),
            file_name="ticket_maintidoc.json",
            mime="application/json",
        )

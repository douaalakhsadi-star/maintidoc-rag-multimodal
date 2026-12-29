"""Lancer depuis ce dossier : python -m streamlit run app.py"""

import hashlib
from pathlib import Path

import streamlit as st

from maintidoc.config import CHAT_MODEL, DATA, OLLAMA_URL, VISION_MODEL
from maintidoc.store import Store

st.set_page_config(
    page_title="MaintiDoc | Assistant documentaire", page_icon="📚", layout="wide"
)
st.title("MaintiDoc")
st.caption(
    "Étape 1 · Assistant documentaire multimodal · Réponses avec références au PDF"
)

store = Store()
try:
    store.initialize()
    documents = store.documents()
except Exception as error:  # noqa: BLE001 - Frontiere UI : afficher les echecs des services externes.
    st.error(
        "Connexion PGVector impossible. Démarrez Docker Desktop puis : docker compose up -d"
    )
    with st.expander("Détail de connexion"):
        st.code(str(error))
    st.stop()

with st.sidebar:
    st.header("Documents")
    uploaded = st.file_uploader("Charger un PDF (100 pages maximum)", type=["pdf"])
    if st.button("Indexer le PDF", disabled=uploaded is None, type="primary"):
        content = uploaded.getvalue()
        if len(content) > 30 * 1024 * 1024 or not content.startswith(b"%PDF-"):
            st.error("Un PDF valide de 30 Mo maximum est requis.")
        else:
            directory = DATA / hashlib.sha256(content).hexdigest()
            directory.mkdir(exist_ok=True)
            path = directory / Path(uploaded.name).name
            path.write_bytes(content)
            bar = st.progress(0.0)
            try:
                from maintidoc.ingest import ingest

                stats = ingest(
                    path,
                    store,
                    lambda value, message: bar.progress(value, text=message),
                )
                st.success(f"Index prêt : {stats['chunks']} fragments.")
                st.rerun()
            except Exception as error:  # noqa: BLE001 - Frontiere UI : afficher les echecs des services externes.
                st.error(
                    "Indexation interrompue. Vérifiez les modèles Ollama et la connexion réseau au premier téléchargement."
                )
                st.exception(error)
    st.divider()
    st.caption(f"Modèle de réponse : {CHAT_MODEL}")
    st.caption(f"Modèle de vision : {VISION_MODEL}")
    st.caption(f"Service local : {OLLAMA_URL}")

if not documents:
    st.info(
        "Chargez « attention is all you need.pdf » dans le panneau de gauche, puis lancez l’indexation."
    )
    st.write(
        "Le premier traitement télécharge les embeddings et CLIP, puis décrit les pages avec le modèle de vision local."
    )
    st.stop()

selected = st.selectbox(
    "PDF à interroger",
    documents,
    format_func=lambda d: f"{d['name']} · {d['stats']['pages']} pages",
)
document_id = selected["id"]
if st.session_state.get("document_id") != document_id:
    st.session_state.document_id = document_id
    st.session_state.messages = []
stats = selected["stats"]
columns = st.columns(4)
for column, key, label in zip(
    columns,
    ["text", "table", "image", "chunks"],
    ["Pages textuelles", "Tableaux détectés", "Vues et images", "Fragments indexés"],
):
    column.metric(label, stats.get(key, 0))
for warning in stats.get("warnings", []):
    st.warning(warning)


def show_result(result):
    st.markdown(result["answer"])
    if result["sources"]:
        with st.expander("Vérifier les sources", expanded=True):
            for row in result["sources"]:
                meta = row["metadata"]
                pages = str(meta["page"])
                if meta.get("page_end", meta["page"]) != meta["page"]:
                    pages += f"–{meta['page_end']}"
                st.markdown(
                    f"**[{row['label']}] {meta['source']} — page {pages} · {meta['kind']}**"
                )
                st.write(row["content"])
                if meta.get("image_path"):
                    st.image(meta["image_path"], width=480)
                    st.caption(
                        "Description générée automatiquement : vérifier la page originale."
                    )
                if meta.get("strategy") == "caption_region":
                    st.caption(
                        "Zone de tableau en texte natif : colonnes non reconstruites, vérifier le PDF."
                    )
    with st.expander("Outils consultés par l’agent"):
        st.json(result["trace"])


for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message["role"] == "assistant":
            show_result(message["result"])
        else:
            st.write(message["content"])

photo = st.file_uploader(
    "Image de référence facultative pour une recherche CLIP",
    type=["png", "jpg", "jpeg"],
)
question = st.chat_input("Posez une question sur le document…")
if question:
    history = [
        {
            "role": m["role"],
            "content": m.get("content", m.get("result", {}).get("answer", "")),
        }
        for m in st.session_state.messages[-6:]
    ]
    with st.chat_message("user"):
        st.write(question)
    photo_path = None
    if photo:
        # Un nom dérivé du contenu évite d'utiliser le nom fourni comme chemin.
        photo_path = DATA / (hashlib.sha256(photo.getvalue()).hexdigest() + ".png")
        photo_path.write_bytes(photo.getvalue())
    try:
        with (
            st.chat_message("assistant"),
            st.spinner("Recherche des preuves et rédaction…"),
        ):
            from maintidoc.agent import ask

            result = ask(question, document_id, store, history, photo_path)
            show_result(result)
        st.session_state.messages.extend(
            [
                {"role": "user", "content": question},
                {"role": "assistant", "result": result},
            ]
        )
    except Exception as error:  # noqa: BLE001 - Frontiere UI : afficher les echecs des services externes.
        st.error(
            "La réponse n’a pas pu être produite. Vérifiez Ollama, les modèles et les détails ci-dessous."
        )
        st.exception(error)

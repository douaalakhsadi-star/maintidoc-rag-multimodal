"""Lecteur LlamaIndex spécialisé + découpage, embeddings, publication atomique."""

import hashlib
import logging
from collections import Counter
from pathlib import Path

from llama_index.core import Document
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.readers.base import BaseReader

from .config import CLIP_MODEL, DATA, TEXT_MODEL, VISION_MODEL
from .extract import extract_pdf
from .models import caption, clip_vector, text_model

logger = logging.getLogger("uvicorn.error")

SIGNATURE = (
    f"v3|{TEXT_MODEL}|{CLIP_MODEL}|{VISION_MODEL}|chunk=100,overlap=15|visual=selective"
)


class MultimodalPDFReader(BaseReader):
    """Adaptateur LlamaIndex avec extraction visuelle sélective."""

    def load_data(self, file, extra_info=None):
        file = Path(file)

        digest = hashlib.sha256(file.read_bytes()).hexdigest()

        logger.info("Extraction du PDF : %s", file.name)

        self.manifest = extract_pdf(
            file,
            DATA / digest / "assets",
        )

        documents = []

        counts = Counter(record["kind"] for record in self.manifest["records"])

        logger.info("Elements extraits : %s", dict(counts))

        for record in self.manifest["records"]:
            metadata = {k: v for k, v in record.items() if k != "text"}

            text = record["text"]

            # Analyse visuelle uniquement pour les images
            # sélectionnées par extract.py.
            if record["kind"] == "image":
                logger.info(
                    "Analyse visuelle de la page %s : %s",
                    record["page"],
                    record.get("image_type"),
                )

                text = caption(record["image_path"])

                metadata["caption_model"] = VISION_MODEL

            documents.append(
                Document(
                    text=text,
                    metadata=metadata,
                    excluded_embed_metadata_keys=list(metadata),
                    excluded_llm_metadata_keys=list(metadata),
                )
            )

        return documents


def ingest(path, store, progress=lambda value, message: None):

    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()

    # Réutilisation uniquement si la signature correspond
    # à la version actuelle du pipeline.
    for document in store.documents():
        if document["id"] == digest and document["signature"] == SIGNATURE:
            logger.info("Index documentaire deja disponible.")

            return dict(
                document["stats"],
                reused=True,
            )

    progress(
        0.05,
        "Extraction et descriptions visuelles sélectives…",
    )

    reader = MultimodalPDFReader()

    documents = reader.load_data(path)

    if not documents:
        raise ValueError("Aucun contenu exploitable dans le PDF.")

    # Découpage des documents en passages.
    nodes = SentenceSplitter(
        chunk_size=100,
        chunk_overlap=15,
    ).get_nodes_from_documents(documents)

    if not nodes:
        raise ValueError("Aucun passage exploitable dans le PDF.")

    logger.info(
        "Nombre de passages : %s",
        len(nodes),
    )

    progress(
        0.5,
        "Embeddings textuels et CLIP…",
    )

    # Vectorisation textuelle.
    embeddings = text_model().get_text_embedding_batch(
        [node.text for node in nodes],
        show_progress=False,
    )

    if len(embeddings) != len(nodes):
        raise ValueError("Nombre d'embeddings incompatible avec les passages.")

    images = {}
    records = []

    for index, (node, embedding) in enumerate(zip(nodes, embeddings)):
        image = node.metadata.get("image_path")

        # Calcul CLIP uniquement pour les images présentes.
        if image and image not in images:
            logger.info(
                "Vectorisation CLIP : page %s",
                node.metadata.get("page"),
            )

            images[image] = clip_vector(image_path=image)

        records.append(
            {
                "id": f"{digest}:{index}",
                "text": node.text,
                "metadata": node.metadata,
                "embedding": embedding,
                "clip": images.get(image),
            }
        )

    # Statistiques documentaires.
    stats = dict(Counter(d.metadata["kind"] for d in documents))

    stats.update(
        chunks=len(records),
        pages=max(d.metadata["page"] for d in documents),
        warnings=reader.manifest["warnings"],
    )

    progress(
        0.95,
        "Publication de l’index documentaire…",
    )

    logger.info(
        "Publication de %s passages dans l'index.",
        len(records),
    )

    # Publication atomique de l'index.
    store.replace(
        digest,
        Path(path).name,
        SIGNATURE,
        stats,
        records,
    )

    progress(
        1.0,
        "Indexation terminée.",
    )

    logger.info(
        "Indexation terminee : %s",
        stats,
    )

    return stats

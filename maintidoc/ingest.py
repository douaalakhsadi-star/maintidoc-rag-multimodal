"""Lecteur LlamaIndex spécialisé + découpage, embeddings, publication atomique."""

import hashlib
from collections import Counter
from pathlib import Path

from llama_index.core import Document
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.readers.base import BaseReader

from .config import CLIP_MODEL, DATA, TEXT_MODEL, VISION_MODEL
from .extract import extract_pdf
from .models import caption, clip_vector, text_model

SIGNATURE = f"v2|{TEXT_MODEL}|{CLIP_MODEL}|{VISION_MODEL}|chunk=100,overlap=15"


class MultimodalPDFReader(BaseReader):
    """Adaptateur LlamaIndex : PyMuPDF assure l'extraction physique du PDF."""

    def load_data(self, file, extra_info=None):
        file = Path(file)
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        self.manifest = extract_pdf(file, DATA / digest / "assets")
        documents = []
        for record in self.manifest["records"]:
            metadata = {k: v for k, v in record.items() if k != "text"}
            text = record["text"]
            if record["kind"] == "image":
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
    for document in store.documents():
        if document["id"] == digest and document["signature"] == SIGNATURE:
            return dict(document["stats"], reused=True)
    progress(
        0.05, "Extraction et descriptions visuelles (peut prendre plusieurs minutes)…"
    )
    reader = MultimodalPDFReader()
    documents = reader.load_data(path)
    # 100 tokens pour rester proche de la limite de 128 wordpieces du modèle multilingue.
    nodes = SentenceSplitter(chunk_size=100, chunk_overlap=15).get_nodes_from_documents(
        documents
    )
    progress(0.5, "Embeddings textuels et CLIP…")
    embeddings = text_model().get_text_embedding_batch(
        [node.text for node in nodes], show_progress=False
    )
    images = {}
    records = []
    for index, (node, embedding) in enumerate(zip(nodes, embeddings)):
        image = node.metadata.get("image_path")
        if image and image not in images:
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
    stats = dict(Counter(d.metadata["kind"] for d in documents))
    stats.update(
        chunks=len(records),
        pages=max(d.metadata["page"] for d in documents),
        warnings=reader.manifest["warnings"],
    )
    progress(0.95, "Enregistrement transactionnel dans PGVector…")
    store.replace(digest, Path(path).name, SIGNATURE, stats, records)
    progress(1.0, "Indexation terminée.")
    return stats

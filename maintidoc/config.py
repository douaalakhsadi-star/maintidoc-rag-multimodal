import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://maintidoc:maintidoc_local@localhost:5433/maintidoc"
)
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen2.5:7b")
VISION_MODEL = os.getenv("VISION_MODEL", "qwen2.5vl:3b")
# Ces modèles et dimensions font partie du format de l'index.
INDEX_BACKEND = os.getenv("MAINTIDOC_INDEX", "pgvector")
if INDEX_BACKEND not in {"pgvector", "qdrant"}:
    raise ValueError("MAINTIDOC_INDEX inconnu")
TEXT_MODEL = (
    "bge-m3:567m"
    if INDEX_BACKEND == "qdrant"
    else "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
CLIP_MODEL = "openai/clip-vit-base-patch32"

# Configuration du reranker
RERANKER_MODE = os.getenv("MAINTIDOC_RERANKER", "off")

if RERANKER_MODE not in {"off", "base", "finetuned"}:
    raise ValueError("MAINTIDOC_RERANKER inconnu")

RERANKER_MODEL_PATH = os.getenv(
    "MAINTIDOC_RERANKER_MODEL",
    str(ROOT / "artifacts/reranker_cpu_pilote/model"),
)

RERANKER_CANDIDATES = 10
RERANKER_TOP_K = 5

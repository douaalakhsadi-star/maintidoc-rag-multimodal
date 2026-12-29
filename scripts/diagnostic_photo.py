"""Diagnostic local des composants, sans document ni photo personnels.

Ne modifie pas les index. Le carre blanc sert uniquement a verifier le calcul
d'un vecteur image, pas a mesurer la qualite de reconnaissance visuelle.
"""

import tempfile
from pathlib import Path


def main():
    from PIL import Image

    from maintidoc.models import clip_vector, text_model

    print("1/3 - CLIP image...", flush=True)
    with tempfile.TemporaryDirectory(prefix="maintidoc_clip_diagnostic_") as temp:
        photo = Path(temp) / "test.png"
        Image.new("RGB", (64, 64), color="white").save(photo)
        vector = clip_vector(image_path=photo)
        if len(vector) != 512:
            raise ValueError("Dimension CLIP image incorrecte.")
        print("CLIP image : OK, 512 dimensions", flush=True)

    print("2/3 - Embeddings textuels...", flush=True)
    vector = text_model().get_query_embedding("schema technique de demonstration")
    if len(vector) != 384:
        raise ValueError("Dimension des embeddings textuels incorrecte.")
    print("Embeddings textuels : OK, 384 dimensions", flush=True)

    print("3/3 - Generation Ollama...", flush=True)
    from langchain_ollama import ChatOllama

    from maintidoc.config import CHAT_MODEL, OLLAMA_URL

    llm = ChatOllama(
        model=CHAT_MODEL,
        base_url=OLLAMA_URL,
        temperature=0,
        num_ctx=8192,
        num_predict=16,
        client_kwargs={"timeout": 180},
    )
    response = llm.invoke("Reponds uniquement par le mot OK.")
    if not isinstance(response.content, str) or not response.content.strip():
        raise ValueError("Generation Ollama vide.")
    print("Generation Ollama : OK", flush=True)
    print(
        "Les trois composants repondent. Le parcours agent/recherche reste a examiner si la photo echoue."
    )


if __name__ == "__main__":
    main()

# MaintiDoc — application unifiee

L'interface Web, l'API et le bot Discord partagent les memes documents et droits.
Les anciennes interfaces pedagogiques sont conservees dans `archive/`.

## Lancement courant

Depuis ce dossier, dans deux terminaux :

```powershell
uv run python lancer_maintidoc.py --user douaa
uv run python bot_discord_etape4.py
```

Configuration du bot : `uv run python -m scripts.configurer_discord`.
Les services PostgreSQL/PGVector et Ollama doivent etre disponibles.
Ne remplacez pas une configuration locale existante sans en verifier le contenu.

## Organisation actuelle

- `maintidoc/` : RAG, API, identites, maintenance et transports.
- `scripts/` : configuration, diagnostics et entrainement.
- `tests/` : tests automatiques ; `tests/legacy/` : verification MCP historique.
- `docs/` : guides, architecture et bilans de validation.
- `archive/` : interfaces et prototypes des etapes precedentes.
- `data/`, `datasets/`, `samples/`, `artifacts/`, `captures/` : donnees et preuves.

## Verification

```powershell
uv run ruff check .
uv run ruff format --check .
uv run python -m unittest discover -s tests -v
```

Les 53 tests precedemment executés sont maintenant decouverts par cette seule
commande. Leur execution doit etre reconfirmee apres le rangement.
Le deploiement Docker complet et l'evaluation a grande echelle restent a terminer.

Voir [le rangement](docs/ORGANISATION.md),
[le guide Web](docs/GUIDE_INTERFACE_UNIFIEE.md) et
[le guide Discord](docs/GUIDE_DISCORD_ETAPE4.md).

---

## Documentation historique de l'etape 1

Les instructions suivantes concernent l'ancien prototype conserve dans `archive/etape1/`.

# MaintiDoc — Étape 1 : RAG agentique multimodal

Projet pédagogique correspondant à la première partie demandée par le professeur Mohamed Youssfi.
Le document de démonstration est `samples/attention is all you need.pdf`.

## Ce qui est réalisé

- Lecteur LlamaIndex spécialisé : extraction PyMuPDF du texte, des tableaux, des images raster et du rendu des pages (pour conserver les figures vectorielles).
- Découpage avec `SentenceSplitter`, embeddings multilingues open source via l'intégration Hugging Face de LlamaIndex.
- Descriptions des images et des vues de pages par Qwen2.5-VL via Ollama, puis indexation des descriptions.
- Vecteurs CLIP pour rechercher les visuels par texte anglais ou par image de référence.
- Persistance PostgreSQL/PGVector : texte en 384 dimensions et images en 512 dimensions. Le stockage PGVector est un adaptateur SQL propre au projet, pas `PGVectorStore` de LlamaIndex.
- Agent LangChain choisissant entre quatre outils : texte, tableaux, descriptions et CLIP.
- Réponse finale de Qwen fondée sur les extraits retrouvés, avec identifiants de sources, document et pages.
- Streamlit : import PDF, sélection du document, dialogue, sources, images et trace des outils.

## Installation sur Windows

Prérequis : **Python 3.11 ou 3.12**, Docker Desktop démarré (moteur Linux) et [Ollama](https://ollama.com/download).
Prévoir plusieurs Go pour les dépendances et modèles ; 16 Go de RAM constituent un point de départ, avec des traitements sensiblement plus lents sur CPU. Ne pas utiliser Python 3.14 pour cette pile sans vérifier les roues PyTorch.

Ouvrir PowerShell dans le dossier contenant ce README :

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
docker compose up -d
ollama pull qwen2.5:7b
ollama pull qwen2.5vl:3b
.\.venv\Scripts\python.exe cli.py doctor
.\.venv\Scripts\python.exe -m streamlit run archive/etape1/app.py
```

Si Python 3.12 est installé, remplacer `py -3.11` par `py -3.12`. Les téléchargements initiaux nécessitent Internet. Il n'y a pas de clé API payante.
Le service Ollama doit écouter sur `http://localhost:11434`. Si nécessaire, lancer `ollama serve` dans un autre terminal.
Si le port 5433 est occupé, modifier le port dans `compose.yaml` et `DATABASE_URL` dans `.env`.
Le mot de passe fourni est réservé à une démonstration locale. La base n'est exposée que sur l'interface locale.

## Première démonstration

1. Charger `samples/attention is all you need.pdf` dans Streamlit.
2. Cliquer sur **Indexer le PDF** et attendre la fin des descriptions et embeddings. Le traitement de toutes les pages peut prendre plusieurs minutes, voire davantage sur CPU.
3. Demander : « Quelle architecture est présentée dans l'article ? »
4. Demander : « Explique le schéma de l'architecture du Transformer. » Vérifier la figure et les sources.
5. Demander : « Quels résultats BLEU sont présentés dans le tableau 2 ? » Vérifier les valeurs sur la page originale.
6. Poser une question de suivi : « Et en traduction anglais-français ? »
7. Demander : « Quel est le mot de passe de la machine ? » Le système doit signaler l'absence d'information.
8. Déplier les **Outils consultés par l'agent** pour montrer la sélection d'outils.

L'article est un support de validation du pipeline, pas un manuel de maintenance. Une démonstration métier exigera ensuite un manuel technique adapté.

## Utilisation en ligne de commande

```powershell
# Extraction seule, sans Ollama ni PostgreSQL :
.\.venv\Scripts\python.exe cli.py extract "samples/attention is all you need.pdf"
# Indexation complète :
.\.venv\Scripts\python.exe cli.py index "samples/attention is all you need.pdf"
# Tests structurels des références :
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

`data/` contient les fichiers chargés, les visuels et le manifeste d'extraction. Les vecteurs et métadonnées sont persistés dans le volume Docker `maintidoc_pg`.
Le rechargement du même contenu réutilise un index dont la signature de modèles est identique. Les erreurs de génération interrompent l'indexation ; aucun faux descriptif n'est substitué.

## Organisation

| Fichier | Rôle |
|---|---|
| `archive/etape1/app.py` | Interface Streamlit et historique de session |
| `maintidoc/extract.py` | Extraction physique et manifeste JSON |
| `maintidoc/ingest.py` | Lecteur LlamaIndex, découpage et indexation |
| `maintidoc/models.py` | Embeddings, CLIP, descriptions visuelles |
| `maintidoc/store.py` | Transactions et recherches PGVector |
| `maintidoc/agent.py` | Outils LangChain et réponse fondée sur les sources |
| `maintidoc/grounding.py` | Validation structurelle des citations |
| `docs/NOTE_TECHNIQUE.md` | Architecture, choix, limites et protocole de validation |
| `docs/VALIDATION.md` | Contrôles réellement effectués dans l'environnement de préparation |

## Installation et lancement avec uv

Prérequis : uv, Docker Desktop et Ollama.

```powershell
uv sync --locked
Copy-Item .env.example .env
docker compose up -d
ollama pull qwen2.5:7b
ollama pull qwen2.5vl:3b
uv run python cli.py doctor
uv run python -m streamlit run archive/etape1/app.py
```

La copie de `.env.example` est nécessaire uniquement à la première installation.

Pour lancer les tests :

```powershell
uv run python -m unittest discover -s tests -v
```
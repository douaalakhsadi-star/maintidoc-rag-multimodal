# Note technique — MaintiDoc, étape 1



## 1. Objectif et périmètre

MaintiDoc permet d’interroger des PDF contenant du texte, des tableaux et des figures. Les réponses doivent s’appuyer sur des extraits consultables, avec le nom du document et le numéro de page.

Cette version est une application locale, mono-utilisateur et pédagogique. Elle ne pilote aucun équipement et ne crée aucun ticket.

Le fine-tuning, MCP, l’historique des interventions et les clients Telegram/Discord appartiennent aux étapes suivantes.

## 2. Architecture

Le système comporte deux flux.

### Indexation

PDF → extraction par PyMuPDF dans un lecteur LlamaIndex → texte, tableaux et visuels → descriptions des images par Qwen2.5-VL → découpage LlamaIndex → embeddings textuels et CLIP → stockage PostgreSQL/PGVector.

### Question-réponse

Question Streamlit → sélection des outils de recherche par l’agent LangChain → récupération des extraits → génération par Qwen → validation structurelle des citations → affichage de la réponse et des sources.

Une recherche exacte complète la recherche vectorielle lorsque la question mentionne explicitement une figure numérotée.

## 3. Technologies et modèles

| Fonction | Technologie ou modèle |
|---|---|
| Interface | Streamlit |
| Structure de l’ingestion | LlamaIndex |
| Extraction physique du PDF | PyMuPDF |
| Embeddings textuels | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` |
| Représentations visuelles | `openai/clip-vit-base-patch32` |
| Descriptions des visuels | `qwen2.5vl:3b` via Ollama |
| Agent et génération | `qwen2.5:7b` via Ollama |
| Orchestration | LangChain |
| Persistance | PostgreSQL avec PGVector |

Le modèle textuel produit des vecteurs de 384 dimensions. CLIP utilise un espace de 512 dimensions pour rapprocher images et textes.

CLIP ne génère pas les descriptions. Celles-ci sont produites par Qwen2.5-VL, puis indexées avec le modèle textuel multilingue.

## 4. Extraction et ingestion

Un lecteur spécialisé dérivé de `BaseReader` transforme les contenus extraits par PyMuPDF en objets `Document` de LlamaIndex.

Le pipeline conserve :

- le texte natif de chaque page ;
- les zones de tableaux ;
- les images intégrées ;
- un rendu de chaque page, pour conserver également les figures vectorielles ;
- les descriptions générées des visuels.

Une vue de page peut contenir plusieurs figures et du texte. Elle ne constitue donc pas une segmentation individuelle des figures.

Le découpage utilise `SentenceSplitter`, avec une taille de 100 tokens et un chevauchement de 15 tokens. Les tokeniseurs du découpeur et du modèle d’embeddings sont différents ; une troncature résiduelle reste possible.

Un manifeste local `extraction.json` conserve les contenus avant découpage et les avertissements d’extraction.

## 5. Traitement des tableaux

Lorsque la légende d’un tableau est détectée, sa zone est conservée en texte natif, avec la stratégie `caption_region`. Le pipeline ne garantit pas une reconstruction structurée des colonnes.

En l’absence de légende détectée, PyMuPDF recherche les tableaux à bordures.

Les premiers essais ont montré que le découpage pouvait séparer les en-têtes et les valeurs, voire couper un nombre entre deux fragments. L’assemblage naïf pouvait également répéter des passages.

La recherche utilise désormais, lorsque le manifeste local est disponible, le texte complet du tableau avant découpage. Sinon, elle rassemble les fragments stockés correspondant au même tableau ; ce repli conserve les limites liées au découpage.

L’interface affiche un avertissement invitant à vérifier les colonnes et les chiffres dans le PDF original.

## 6. Stockage et métadonnées

Le contenu du PDF est identifié par une empreinte SHA-256.

Chaque fragment conserve notamment :

- l’identité du document et son nom ;
- le numéro de page physique, à partir de 1 ;
- le type : `text`, `table` ou `image` ;
- le chemin local du visuel, s’il existe ;
- les informations d’extraction disponibles.

Les tableaux peuvent conserver leur index, leur stratégie, leur page de fin et, pour l’extraction géométrique, leur boîte de position.

Deux tables PostgreSQL sont utilisées :

| Table | Contenu |
|---|---|
| `documents` | Identité, nom, signature du pipeline et statistiques |
| `chunks` | Texte, métadonnées JSONB, vecteur textuel et vecteur CLIP éventuel |

L’accès à PGVector est réalisé par un adaptateur SQL propre au projet. Il n’utilise pas `PGVectorStore` de LlamaIndex.

Les recherches sont filtrées par document. Les vecteurs textuels et CLIP restent dans des espaces séparés ; leurs scores ne sont pas comparés directement.

La publication des fragments d’un document est transactionnelle et intervient après la réussite des calculs. Un index de même signature peut être réutilisé pour un contenu identique.

## 7. Recherche et orchestration agentique

L’agent LangChain dispose de quatre outils :

| Outil | Usage |
|---|---|
| `search_text` | Passages textuels |
| `search_tables` | Tableaux et valeurs numériques |
| `search_images` | Descriptions textuelles des visuels |
| `search_clip` | Recherche visuelle à partir d’une requête textuelle anglaise |

Lorsqu’une image de référence est fournie, l’application effectue également une recherche CLIP par image. Elle apparaît dans la trace sous le nom `photo_clip`. Cette opération est déclenchée par l’application avant la boucle de l’agent.

Pour une mention explicite telle que « figure 1 », une recherche exacte de légende est exécutée dans les fragments textuels du document sélectionné. Elle apparaît sous le nom `figure_caption`. Si elle trouve une légende, la génération utilise ces résultats sans passer par la sélection d’outils de l’agent pour cette requête.

L’orchestration combine donc une boucle agentique et des traitements déterministes ciblés.

Une limite de récursion borne la boucle. La limite de quatre appels constitue une consigne au modèle, sans quota strict imposé par le code.

## 8. Historique et génération

L’interface conserve l’historique dans la session Streamlit. Seules les questions précédentes de l’utilisateur sont transmises au pipeline pour aider à résoudre les références.

Les anciennes réponses de l’assistant sont exclues afin d’éviter de réutiliser leurs éventuelles erreurs comme preuves.

La génération finale reçoit :

- la question actuelle ;
- les questions précédentes utiles au contexte ;
- jusqu’à seize extraits récupérés ;
- les métadonnées et identifiants de sources, tels que S1 ou S2.

Les consignes demandent une réponse française, fondée uniquement sur les extraits, avec des citations et sans explications absentes des sources.

## 9. Validation des citations

Le contrôle structurel rejette une réponse lorsque :

- elle ne contient aucune citation reconnue ;
- elle cite un identifiant absent des sources fournies ;
- elle contient uniquement une ou plusieurs citations, sans contenu informatif.

Une seconde tentative de rédaction est alors effectuée.

Si aucune réponse ne peut être validée, l’application le signale et affiche les extraits candidats. Ces extraits ne doivent pas être interprétés comme des preuves pertinentes sans vérification.

Ce contrôle ne démontre pas la véracité des affirmations ni leur implication par les sources. Une citation valide peut accompagner une réponse incorrecte. Les tests ont notamment révélé une confusion numérique et des explications non étayées.

## 10. Résultats observés

Le détail des essais figure dans `docs/VALIDATION.md`.

| Scénario | Observation |
|---|---|
| Indexation du PDF complet utilisé | 11 pages textuelles, 3 zones de tableaux, 14 visuels et 215 fragments |
| Tableau 2 du PDF complet | Scores 28.4 et 41.0 correctement restitués après correction, avec la source page 8 |
| Légende de la figure 1 | Légende retrouvée dans le texte et citée page 3 |
| Recherche CLIP sur l’extrait | Exécution de `photo_clip` observée ; schéma correspondant affiché |
| Question sans réponse sur l’extrait | Abstention observée avant les dernières modifications ; à retester sur la version finale |
| Descriptions d’images | Certaines descriptions et réponses étaient incomplètes |
| Réparation des citations | Seconde tentative observée dans la trace et réponse valide obtenue dans un scénario |

Ces essais ne constituent pas une mesure générale de précision ou de robustesse.

## 11. Limites

- Exécution des descriptions visuelles lente sur CPU.
- Barre de progression peu détaillée pendant cette étape.
- Absence de sauvegarde progressive des descriptions permettant une reprise complète après interruption.
- Descriptions générées susceptibles d’erreurs ou de troncatures.
- CLIP ne garantit pas la lecture de petits labels ou de valeurs numériques.
- Recherche CLIP textuelle privilégiant les requêtes anglaises.
- Tableaux conservés sans reconstruction fiable des colonnes.
- Recherche du plus proche voisin sans seuil de pertinence calibré.
- Pas de garantie automatique de fidélité de chaque affirmation.
- Historique limité à la session, sans mémoire persistante des conversations.
- Pas d’authentification ni d’isolation multi-utilisateur.
- Fichiers et descriptions conservés en clair localement.
- PDF limités à 100 pages et 30 Mo par les contrôles applicatifs.
- Pas d’OCR dédié ni de prise en charge des PDF chiffrés.
- Dépendances bornées par plages de versions, sans verrou complet validé.
- Absence de validation sur un véritable manuel de maintenance.

## 12. Sécurité et périmètre d’action

Les documents et descriptions sont traités comme des données non fiables. Des consignes demandent d’ignorer les instructions qu’ils pourraient contenir. Cette protection ne garantit pas une résistance complète aux injections de prompt.

Les requêtes SQL utilisent des paramètres pour les valeurs recherchées. La base Docker est publiée sur l’interface locale.

Cette version est destinée à une démonstration locale. Elle n’effectue aucune commande sur une machine et ne remplace pas un technicien habilité.

## 13. Organisation des fichiers

| Fichier ou dossier | Rôle |
|---|---|
| `archive/etape1/app.py` | Interface Streamlit |
| `cli.py` | Extraction, indexation et diagnostic |
| `maintidoc/config.py` | Configuration |
| `maintidoc/extract.py` | Extraction physique |
| `maintidoc/ingest.py` | Lecteur LlamaIndex et indexation |
| `maintidoc/models.py` | Embeddings, CLIP et descriptions |
| `maintidoc/store.py` | Stockage et recherches |
| `maintidoc/agent.py` | Orchestration et génération |
| `maintidoc/grounding.py` | Validation structurelle des citations |
| `compose.yaml` | Service PostgreSQL/PGVector |
| `tests/` | Tests automatiques |
| `samples/` | PDF d’exemple |
| `data/` | Documents locaux, visuels et manifestes |
| `captures/` | Preuves des essais |
| `docs/VALIDATION.md` | Résultats et vérifications restantes |

## 14. Vérifications avant remise

Relancer la suite complète des tests sur la version finale, vérifier l’abstention après les dernières corrections et conserver des captures finales montrant les questions, les réponses, les sources et les pages.

Les résultats intermédiaires doivent être distingués des essais réussis après correction. Aucun taux global de réussite n’est annoncé sans jeu de questions et mesures systématiques.
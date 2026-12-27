# Bilan de validation 

## Périmètre

Validation de l’étape 1 : RAG agentique multimodal avec LlamaIndex, PostgreSQL/PGVector, CLIP, Qwen via Ollama, LangChain et Streamlit.

Les observations ci-dessous proviennent des tests manuels et des captures réalisés pendant la préparation du projet. Elles ne constituent pas une évaluation exhaustive.

## Installation et services

- Environnement Python 3.12 créé et dépendances installées.
- Vérification des dépendances avec `pip check` : aucune incompatibilité signalée.
- PostgreSQL avec PGVector démarré dans Docker ; conteneur indiqué comme `healthy`.
- Modèles `qwen2.5:7b` et `qwen2.5vl:3b` téléchargés dans Ollama.
- Vérification avec `cli.py doctor` : services prêts.
- Interface Streamlit accessible sur `http://localhost:8501`.

## Documents indexés

Deux versions ont été utilisées :

| Document | Pages textuelles | Zones de tableaux | Visuels | Fragments indexés |
|---|---:|---:|---:|---:|
| `test_multimodal.pdf` : extrait pour les premiers tests | 2 | 1 | 3 | 39 |
| `attention is all you need (2).pdf` : PDF complet utilisé ensuite | 11 | 3 | 14 | 215 |

Les visuels comprennent des rendus de pages et des images intégrées. Le nombre de zones de tableaux désigne les régions conservées par le pipeline, sans garantir une reconstruction structurée des colonnes.

## Tests manuels observés

### Recherche dans un tableau du PDF complet

Question : recopier les scores BLEU du modèle Transformer (big), pour EN-DE et EN-FR.

Après correction de la récupération du tableau :

- EN-DE : 28.4.
- EN-FR : 41.0.
- Source affichée : tableau 2, page 8 du PDF complet.
- La source contient les en-têtes et la ligne concernée.
- L’utilisation de l’outil `search_tables` a été observée pendant les essais.

Résultat : scénario réussi après correction.

### Recherche de la légende d’une figure du PDF complet

Question : rechercher dans le texte la légende de la figure 1, la recopier et citer sa page.

Résultat obtenu : « The Transformer - model architecture. »

La réponse cite un extrait textuel de la page 3 contenant cette légende.

Résultat : scénario réussi après ajout d’une recherche exacte des légendes numérotées.

### Recherche par descriptions d’images

Sur l’extrait de deux pages, l’outil `search_images` a retrouvé des fragments associés au schéma du Transformer. La source et le visuel ont été affichés.

Sur le PDF complet, le schéma de la page 3 a été retrouvé, mais une description générée était incomplète et a conduit à une réponse inachevée.

Résultat : récupération visuelle observée ; qualité des descriptions et des réponses encore variable.

### Recherche CLIP à partir d’une image

Une capture du schéma du Transformer a été chargée comme image de référence sur l’extrait de deux pages.

La trace montre :

- `photo_clip` : 3 résultats.
- `search_images` : 5 résultats.

Le schéma correspondant a été affiché avec une source de la page 1 de l’extrait.

Résultat : exécution de la recherche CLIP confirmée pour ce scénario. La réponse finale était réduite à une citation lors de cet essai ; la génération a ensuite été corrigée. Ce test ne mesure pas la précision générale de CLIP.

### Information absente du document

Question : température maximale de fonctionnement d’une machine.

Sur l’extrait de deux pages, l’application a indiqué que les documents ne permettaient pas de répondre avec des références vérifiables, sans inventer de température.

Résultat : abstention observée dans ce scénario, avant les dernières modifications du traitement des réponses non validées. À retester sur la version finale.

### Restitution d’une formule

La formule `LayerNorm(x + Sublayer(x))` a été retrouvée dans le texte de l’extrait et citée avec sa page.

Des essais ont aussi montré des explications non étayées, une contradiction et un respect imparfait de la consigne de format.

Résultat : formule retrouvée ; fidélité et respect des consignes à surveiller.

## Corrections apportées pendant les tests

- Connexion PostgreSQL : utilisation explicite d’IPv4 pour `localhost` et délai maximal de connexion.
- Génération : exclusion des anciennes réponses de l’assistant du contexte transmis comme historique.
- Citations : rejet des réponses constituées seulement d’un identifiant et ajout d’une tentative de réparation.
- Tableaux : utilisation du texte complet conservé dans le manifeste d’extraction pour éviter de couper les nombres lors de l’assemblage des fragments.
- Figures : recherche exacte des légendes numérotées dans le texte du PDF sélectionné.

## Tests automatiques

Le bilan initial consignait neuf tests automatiques réussis, portant sur les citations, la boucle LangChain avec un modèle simulé, l’ingestion et deux états de l’interface Streamlit.

Des tests ciblés supplémentaires ont été exécutés pendant les corrections, notamment sur la connexion, les tableaux et les réponses réduites à une citation.

Ces vérifications ne remplacent pas les essais avec les modèles réels. La suite complète doit être relancée sur la version finale avant remise ; aucun total global actualisé n’est affirmé ici.

## Limites connues

- Analyse des images lente sur CPU.
- Progression visuelle peu détaillée pendant la génération des descriptions.
- Descriptions d’images parfois incomplètes ou erronées.
- Tableaux conservés en texte natif ; colonnes et valeurs à contrôler sur le PDF original.
- Validation des identifiants de citations, sans garantie que chaque affirmation soit démontrée par la source.
- Lorsque la réponse finale n’est pas validée, des extraits candidats sont affichés : leur présence ne prouve pas leur pertinence.
- Recherche exacte des figures utilisée comme complément déterministe à l’agent.
- Pas encore de mesure systématique de précision, de fidélité ou de temps de réponse.
- Tests effectués sur un article scientifique, sans validation sur un véritable manuel de maintenance.

## Preuves

Le dossier `captures/` contient les captures enregistrées pour illustrer les essais.

Certaines captures correspondent aux versions intermédiaires : elles documentent les problèmes rencontrés et doivent être distinguées des résultats obtenus après correction.
Test hors document sur le PDF complet : aucune température inventée.
L’application affiche une réponse non validée accompagnée d’extraits non pertinents.
Limite restante : distinguer explicitement l’absence d’information d’un problème de validation des citations.
## Vérifications finales avant remise

- Relancer la suite complète des tests automatiques.
- Retester l’abstention après les dernières corrections.
- Retester une question textuelle, une question sur un tableau et une recherche visuelle sur le PDF complet.
- Conserver les captures finales avec la question, la réponse, la source et la page.
- Mettre la note technique en cohérence avec l’implémentation finale.

## Conclusion de validation

Le pipeline a indexé le PDF complet et produit des réponses vérifiables dans plusieurs scénarios. Les principaux composants de l’étape 1 fonctionnent, avec des limites documentées sur les descriptions visuelles et la fidélité de génération.

Le fine-tuning, MCP, les tickets de maintenance et les clients Telegram/Discord ne font pas partie de cette validation.
## Étape 2 — Premier essai de fine-tuning du reranker

- Modèle : cross-encoder/mmarco-mMiniLMv2-L12-H384-v1.
- Entraînement sur CPU : 2 époques, adaptation des deux dernières couches et de la tête de classement.
- Données d’entraînement : 33 exemples pour 6 questions.
- Évaluation : 13 exemples pour 2 questions distinctes de l’entraînement.
- Annotations relues par l’assistant ; absence de validation humaine indépendante.
- nDCG@5 : 1,0 avant et après.
- MRR@5, avec pertinence 2 : 1,0 avant et après.
- Conclusion : entraînement exécuté, mais aucune amélioration mesurée sur ce petit test.
- Limites : un seul document, deux questions d’évaluation et présence de passages ajoutés manuellement.
- Le reranker adapté n’est pas intégré au RAG.
- Suite prévue : élargir l’évaluation avant toute décision d’intégration.
## Évaluation complémentaire du reranker

- 60 candidats pour 10 nouvelles questions, annotés par l’assistant.
- Comparaison des modèles figés avec le même tokenizer.
- nDCG@5 : 0,9142 pour les deux modèles.
- MRR@5 : 0,8889 pour les deux modèles, calculée sur les 9 questions disposant d’un candidat de pertinence 2.
- Aucun gain mesuré après fine-tuning.
- Limites : même document que l’entraînement, 9 passages déjà vus et seulement 2 groupes de candidats sans passage partagé.
- Rapport : artifacts/comparaison_evaluation_02_tokenizer_commun.json.
- Décision : ne pas remplacer le modèle initial par le modèle adapté.
## Étape 3 — Démonstration MCP et validation humaine

- Serveur MCP local avec trois outils : liste des équipements, consultation des interventions et préparation d’un brouillon.
- Agent LangChain connecté au serveur MCP et au modèle Ollama.
- Interface Streamlit de maintenance testée séparément du RAG documentaire.
- Historique fictif consulté avec les références INT-DEMO-001 et INT-DEMO-002.
- Brouillon enregistré en attente d’approbation humaine.
- Ticket de démonstration créé après confirmation dans l’interface, avec nom du validateur et horodatage.
- Tests MCP réussis, y compris le refus des références incorrectes et de l’affirmation absolue testée.
- Limites : données fictives, nom du validateur non authentifié, aucune connexion à une GMAO réelle.
- Reste à réaliser : raccordement au RAG documentaire et tests du parcours combiné.
## Étape 3 — Test de l’interface commune RAG et MCP

- Recherche documentaire et consultation MCP exécutées dans la même interface.
- Figure 1 retrouvée en page 3, avec la référence [DOC1:S1].
- Deux interventions fictives affichées : INT-DEMO-001 et INT-DEMO-002.
- Brouillon préparé après autorisation et demande explicite.
- Ticket local de démonstration enregistré après validation humaine.
- Nom du validateur, horodatage et contenu approuvé conservés.
- Export : captures/tickets_demonstration_etape3.json.
- Limites : données fictives, validation locale sans authentification et aucune connexion à une GMAO réelle.
- Ces essais valident les scénarios décrits, pas tous les comportements possibles de l’agent.
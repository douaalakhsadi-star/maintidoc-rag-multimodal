# Essai de BGE-M3 et Qdrant

Le lancement Docker habituel conserve PGVector et MiniLM. Le fichier compose.qdrant.yaml ajoute un service interne, un volume indépendant et une image API distincte. Aucune copie automatique des anciens vecteurs. Les droits applicatifs restent gérés par l’API.

## Contrôler les fichiers localement

Depuis la racine, lancer `uv run python -m scripts.corpus`. La commande vérifie les empreintes, les tailles, les nombres de pages et les doublons de data/corpus/inventaire_maintidoc_30.csv. Elle ne transmet aucun PDF. Le contrôle initial a trouvé 30 fichiers et 673 pages. Il ne vérifie ni les droits ni la qualité du texte.

## Tester sans basculer l’application

Dans PowerShell, exécuter `.\scripts\valider_qdrant.ps1`. Le script télécharge le modèle et l’image Qdrant, construit l’image API et utilise uniquement un PDF fictif dans maintidoc_smoke_v1. Prévoir un téléchargement et de la place pour la construction. Ollama est partagé avec l’application. Attendre la fin des requêtes en cours.

Le test doit afficher « PDF fictif, BGE-M3, écriture et recherche Qdrant : OK ». Il vérifie la recherche d’un passage unique et de sa légende. La qualité du classement et la recherche CLIP nécessitent des essais séparés.

## Activer après le test

La nouvelle bibliothèque sera vide tant que les documents ne seront pas réindexés. Prévoir une interruption de l’API.

```powershell
$cfg = @("-f","compose.yaml","-f","compose.override.yaml","-f","compose.qdrant.yaml")
docker compose @cfg up -d --wait api
docker compose @cfg exec -T api python -m scripts.check_docker
```

Pour chaque notice dont les droits ont été vérifiés, inscrire son empreinte complète et la référence de la permission dans data/corpus/autorisations.csv, en UTF-8 avec l’en-tête `SHA256;Justification`. Conserver ce fichier localement. Une justification non vide enregistre une décision humaine. Elle ne prouve pas la validité de la licence.

```powershell
docker compose @cfg exec -T api python -m scripts.corpus --importer --limit 1
```

L’import passe par la session Web locale et ignore les documents déjà visibles. Sur CPU, les descriptions d’images peuvent prendre beaucoup de temps. Contrôler les réponses et les pages citées avant de traiter les autres notices. L’API limite chaque PDF à 100 pages et 30 Mio. La session et les fichiers extraits restent partagés entre les deux modes.

Pour revenir au moteur précédent, exécuter `docker compose up -d --wait api` puis `docker compose @cfg stop qdrant`. Conserver les volumes.

## Limites

La collection maintidoc_bge_m3_v1 utilise des vecteurs nommés text (1024 dimensions) et clip (512). Un manifeste par PDF indique la génération visible après publication. Les anciennes générations et les lots interrompus restent sur disque. Prévoir leur nettoyage avant des réimportations fréquentes. Qdrant est réservé au réseau Docker de confiance.

Références utiles — [BGE-M3](https://ollama.com/library/bge-m3:567m), [embeddings Ollama](https://docs.ollama.com/api/embed), [vecteurs Qdrant](https://qdrant.tech/documentation/manage-data/vectors/).

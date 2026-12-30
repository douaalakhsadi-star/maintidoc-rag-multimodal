# MaintiDoc avec Docker Compose

Ce lancement complete `compose.yaml` avec `compose.override.yaml` (charge
automatiquement par Compose). Il conserve le service PostgreSQL `db` et le volume
`maintidoc_pg` existants. Aucun changement du mot de passe PostgreSQL n'est effectue.

## Configuration

La configuration Web/Discord doit deja fonctionner localement :
`data/etape4/web_session.json`, `data/etape4/discord_secret.json` et
`data/etape4/maintenance.sqlite3` doivent exister. L'installation fournie ne les
remplace pas. Les identifiants, droits, tickets et checkpoints utilisent les memes
fichiers qu'avant. Arreter le lanceur local et le bot local avec Ctrl+C avant
d'utiliser les conteneurs ; ne pas lancer les deux modes simultanement.

Ouvrir PowerShell dans la racine du projet :

```powershell
docker compose config --quiet
docker compose build api
docker compose up -d db ollama
docker compose exec ollama ollama pull qwen2.5:7b
docker compose exec ollama ollama pull qwen2.5vl:3b
docker compose up -d api web bot
docker compose ps
docker compose exec api python -m scripts.check_docker
```

Les images, dependances PyTorch, embeddings et modeles representent plusieurs Go.
Les premiers telechargements exigent Internet et peuvent etre longs. Si `CHAT_MODEL`
ou `VISION_MODEL` sont personnalises dans `.env`, remplacer les deux noms dans les
commandes de telechargement par les memes valeurs. Le lancement utilise le CPU ;
aucun GPU n'est automatiquement attribue. La RAM disponible dans Docker Desktop
doit permettre le chargement du plus grand modele ; les essais de latence et de
consommation restent a effectuer sur la machine de demonstration.

Interface : http://127.0.0.1:8505 . Tester ensuite `/start` et `/documents` dans
Discord, puis une question avec document choisi, une photo et le parcours de ticket.
Les premieres questions peuvent attendre le telechargement des embeddings depuis
Hugging Face. Le controle HTTP ne prouve pas la qualite des reponses ni l'inference.

Pour arreter uniquement l'application, en conservant PostgreSQL :

```powershell
docker compose stop bot web api ollama
```

## Persistance et limites

- PostgreSQL : volume historique `maintidoc_pg`, meme nom de projet Compose.
- Documents, droits et tickets : montage du dossier `./data` dans l'API.
- Modeles Ollama : volume `maintidoc_ollama`, distinct des modeles installes sous Windows.
- Embeddings/CLIP : volume `maintidoc_huggingface`, charge au premier usage.
- Web et bot : seulement les fichiers de session necessaires, montes en lecture seule.
- MCP reste un sous-processus de l'API ; un seul worker partage les verrous existants.

Ne pas utiliser `docker compose down -v` : cette option supprimerait les volumes.
Ne pas changer le nom de projet avec `-p` : cela selectionnerait d'autres volumes.
Les anciennes metadonnees d'images peuvent contenir des chemins Windows ; l'API
unifiee ne les expose pas et la recherche utilise les vecteurs deja indexes.
Les anciennes interfaces de `archive/` ne sont pas lancees dans cette image.

Le fichier `.dockerignore` limite les sources envoyees au build : ni `.env`, ni
`data/`, ni sauvegarde ni jeton Discord ne sont inclus dans l'image. Les cles sont
chargees depuis les fichiers locaux au demarrage des processus. La session Web
reste attribuee a un operateur local ; ce montage n'ajoute pas d'authentification
Web multiutilisateur. Le seul port applicatif publie est 8505 sur 127.0.0.1.
L'API et Ollama restent sur le reseau Compose. PostgreSQL conserve son port local
5433. Aucun service n'est prevu pour une exposition publique dans cette configuration.

`uv.lock` fixe les dependances Python. uv 0.14.0 et Ollama 0.40.26 sont fixes dans les
fichiers. L'image Python 3.12 et l'image PGVector pg16 restent des tags de serie,
pas des digests immuables. Pour le dossier de remise, conserver les identifiants
reellement utilises avec `docker compose images` et les digests de modeles fournis
par l'API Ollama. Les tags des modeles peuvent evoluer ; ce n'est pas encore une
reproduction stricte par digest.

## Verification

```powershell
uv run ruff check .
uv run ruff format --check .
uv run python -m unittest discover -s tests -v
docker compose ps
docker compose exec api python -m scripts.check_docker
docker compose logs --tail 15 bot
```

Le statut healthy de l'API teste uniquement `/health`. La connexion Discord doit
etre confirmee par le message de connexion du bot et par `/start`. Un statut Up
du bot seul ne prouve pas la connexion au service Discord.

En cas d'echec de construction ou de demarrage, conserver le message d'erreur sans
copier les fichiers de session ni leurs cles. Ne pas modifier `uv.lock` pour masquer
une incompatibilite : corriger la configuration et documenter le nouvel essai.

## Sources

- [uv dans Docker](https://docs.astral.sh/uv/guides/integration/docker/)
- [Ollama dans Docker](https://docs.ollama.com/docker)
- [Version uv 0.14.0](https://github.com/astral-sh/uv/releases/tag/0.14.0)
- [Version Ollama 0.40.26](https://github.com/ollama/ollama/releases/tag/v0.40.26)

Preparation verifiee par tests unitaires du chargement de configuration. Build Linux,
Compose, connexion Discord et inference dans les conteneurs restent a valider sur
la machine de demonstration avant de qualifier le deploiement de reussi.

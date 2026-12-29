# MaintiDoc — client Discord de l'etape 4

Le choix de messagerie est Discord. Le bot utilise le meme backend FastAPI,
la meme bibliotheque documentaire et les memes workflows que l'interface Web.
Telegram n'est pas necessaire pour ce choix pedagogique.

## Prerequis

- Application Discord MaintiDoc creee et installee sur le serveur de test.
- Installation pour une guilde, scopes `bot` et `applications.commands`.
- Permissions Voir les salons et Envoyer des messages ; pas Administrateur.
- Aucun intent privilegie requis : pas de lecture generale du contenu des
  messages ni de liste des membres. Les photos passent par une commande slash.
- Dependances du projet synchronisees avec uv ; discord.py >=2.6,<3.

## Configuration locale

Dans Discord, activer Parametres utilisateur > Avances > Mode developpeur.
Le clic droit sur le serveur permet de copier son identifiant. Le clic droit
sur son propre profil permet de copier l'identifiant utilisateur. Ce sont des
identifiants numeriques, pas le nom affiche du serveur ou de la personne.

Dans le portail developpeur, page Bot, generer un jeton avec Reset Token.
Le conserver localement ; ne pas le coller dans un chat, une capture, un commit
ou une ligne de commande en clair.

Le lanceur Web doit deja avoir prepare data/etape4/web_session.json.
Executer depuis le dossier du projet :

```powershell
uv run python -m scripts.configurer_discord
```

Saisir les deux identifiants et le jeton dans le terminal. Le jeton est saisi
avec getpass, sans echo. Il est conserve dans data/etape4/discord_secret.json.
L'association reprend l'identite de l'operateur Web local et ses droits ; seuls
les administrateurs locaux de confiance doivent executer cette commande.
Il n'y a pas d'auto-inscription depuis Discord.

Le fichier du jeton, les cles de liaison et les bases doivent rester prives,
dans data/, ignore par Git. Ils ne sont pas chiffres au repos par ce prototype :
les protections du compte Windows/du volume prive restent necessaires.

Redemarrer le lanceur pour appliquer le choix Discord au backend :

```powershell
uv run python lancer_maintidoc.py --user douaa
```

Dans un autre terminal du meme dossier :

```powershell
uv run python bot_discord_etape4.py
```

Le bot synchronise les commandes uniquement sur le serveur configure.
La premiere commande est `/start`. Tous les retours sont ephemeres, visibles
par la personne qui lance la commande, et les mentions actives sont desactivees.

## Commandes

| Commande | Fonction |
|---|---|
| /start | Verifier l'identite ; afficher son propre identifiant et celui du serveur |
| /documents | Lister uniquement ses PDF autorises et leurs prefixes d'identifiant |
| /ask | Question ; document facultatif s'il n'existe qu'un PDF autorise |
| /analyze | Joindre une photo JPEG/PNG, poser une question et choisir le document |
| /history | Historique fictif d'un equipement autorise |
| /tickets | Tickets locaux fictifs ouverts ; affichage des dix premiers |
| /create_ticket | Consulter et preparer le brouillon, sans creer de ticket |
| /approve | Reafficher integralement le brouillon et les boutons de confirmation |
| /cancel | Refuser son workflow en attente |

La creation n'a lieu qu'apres le clic humain sur le bouton de confirmation
associe au contenu exact affiche. Le serveur verifie l'identite, les droits,
le contenu, la relecture non expiree et l'idempotence. Un autre compte ne peut
pas approuver le workflow. Les boutons expirent apres dix minutes ; `/approve`
permet une nouvelle relecture, notamment apres redemarrage du bot.

Les questions et photos ne disposent d'aucun outil de creation de ticket.
Les documents restent des donnees non fiables ; ce cloisonnement ne prouve pas
que le modele ne produira jamais de texte influence par une injection.

## Limites et evaluation

Les appels documentaires sont executes apres une reponse differee privee.
Le client HTTP attend au plus dix minutes. Une generation tres lente peut
depasser cette limite ; aucune creation ne doit etre supposee reussie apres
une erreur ou un delai d'attente. Les workflows permettent de relire l'etat.

Les photos servent a retrouver des extraits et descriptions du PDF par CLIP ;
ce n'est pas une identification certaine d'equipement ni un diagnostic garanti.
Toutes les interventions et tous les tickets sont fictifs.

`tests/test_discord.py` utilise des interactions simulees, un transport
HTTP simule et de vrais controles d'identite FastAPI/SQLite. Il ne se connecte
pas a Discord et ne mesure pas la qualite du RAG. Les essais manuels avec le
vrai bot sont maintenant observes pour les questions, la photo, l'historique,
la confirmation, la liste des tickets, l'annulation et un refus d'equipement.
Voir VALIDATION_DISCORD_ETAPE4.md pour leur portee exacte. Compose complet et
l'evaluation d'environ 150 scenarios restent a effectuer. Ne pas presenter
les tests simules comme une validation reseau reelle.

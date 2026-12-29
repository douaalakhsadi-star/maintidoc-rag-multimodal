# MaintiDoc — interface commune, increment de l'etape 4

## Application unique

`app_maintidoc.py` remplace les ecrans separes pour l'usage courant. Ses deux
espaces utilisent le meme backend FastAPI, les memes identites et permissions :

- Documents et photos : import PDF par l'administrateur documentaire, selection
  d'un PDF autorise, questions et photo facultative, reponse et extraits cites.
- Maintenance : historique, tickets ouverts, preparation, relecture exacte,
  approbation ou annulation, reprise d'un workflow persistant.

Les anciennes interfaces restent dans le depot pour l'historique du projet.
Le RAG de `maintidoc/agent.py` et le workflow LangGraph/MCP de l'etape 3 sont
reutilises ; leurs traitements ne sont pas reimplementes dans l'interface.

## Lancement local

Depuis le dossier contenant pyproject.toml, avec Docker Desktop et Ollama :

```powershell
docker compose up -d db
uv run python lancer_maintidoc.py --user douaa --include-existing-documents
```

Ouvrir http://127.0.0.1:8505. Le lanceur demarre aussi FastAPI sur
127.0.0.1:8004. Ctrl+C arrete les processus de ce lancement. Le nom `douaa`
represente une identite attribuee par l'administrateur local, pas une connexion
Web authentifiee. Le lanceur donne explicitement a cet operateur les droits
d'administration documentaire et de creation de tickets fictifs.

`--include-existing-documents` attribue a cet operateur un acces aux PDF deja
indexes. Sans ce parametre, seuls les droits deja attribues sont conserves.
Si PGVector est indisponible au lancement, les PDF existants ne sont pas
attribues ; demarrer PostgreSQL puis relancer avec ce parametre.

Ne pas lancer deux instances du lanceur sur les memes ports. Les cles et bases
sont dans data/etape4/, ignore par Git. Le fichier web_session.json contient
des secrets : ne pas le partager ni le publier. Le backend utilise un seul worker.

## Permissions et limites

L'identite Web locale et les comptes Telegram ont des espaces d'identifiants
distincts. Des cles de liaison differentes determinent le client cote serveur.
Un compte Telegram ne peut pas se declarer compte Web dans le corps d'une requete.
L'administrateur pourra associer explicitement les deux clients a la meme
identite avec IdentityDirectory.link_account ; il n'y a pas d'auto-inscription.

La confiance porte sur le bot, le serveur Web local, le backend et les fichiers
du serveur. Les interfaces ne sont pas destinees a etre exposees sur Internet
sans une authentification Web appropriee et une liaison HTTPS privee entre
services. Tous les onglets de ce lancement Web utilisent le meme operateur.

Les permissions documentaires sont verifiees avant et apres la generation.
Les listes retournent uniquement les documents autorises. Les chemins locaux
des images extraites ne sont pas renvoyes au client. Les photos sont validees,
normalisees puis supprimees apres traitement. Limites : PDF 30 Mo / 100 pages,
photo JPEG ou PNG 5 Mo / 16 millions de pixels, 30 commandes par minute par
utilisateur dans une fenetre fixe, une inference ou indexation a la fois.

La photo sert de reference visuelle CLIP pour rechercher dans le PDF choisi.
Cela ne garantit pas l'identification d'un equipement ni un diagnostic. Les
citations sont controlees structurellement ; leur pertinence semantique et les
attaques par injection restent a evaluer avec de vrais documents et modeles.
Les demandes documentaires n'ont aucun outil de creation de ticket.

## Verification

```powershell
uv run python -m tests.test_identities
uv run python -m tests.test_backend
uv run python -m tests.test_unified_app
```

Le dernier script teste les routes documentaires avec un RAG simule et l'ecran
avec AppTest. Il ne mesure pas la qualite des reponses reelles. Les autres
tests de l'etape 3 verifient le vrai MCP et la persistence LangGraph.

Validation observee dans l'environnement utilisateur : six tests d'identites,
six tests du backend avec le vrai MCP et douze tests de l'interface commune
(dont les trois tests de regression sur les legendes de figures) reussis.
Essais manuels observes : legende exacte de la figure 1, page 3 ; photo retrouvee
sur cette page ; historique fictif a deux interventions ; brouillon en attente,
puis ticket confirme par douaa dans l'interface commune.

Un premier essai photo a retourne une erreur 503 generique ; les composants
et le parcours complet ont ensuite repondu au diagnostic, puis l'interface a
reussi. La cause de cet echec intermittent n'est pas etablie. Ne pas le
presenter comme une panne identifiee et corrigee.

La messagerie choisie est desormais Discord (voir GUIDE_DISCORD_ETAPE4.md).
Le bot reel, Compose complet et l'evaluation d'environ 150 scenarios restent
a valider/terminer pour l'etape 4.

# Etape 3 — Workflow LangGraph et MCP

## Perimetre

Maintenance exclusivement fictive pour POMPE-DEMO-01. L'interface documentaire
existante reste dans app_etape3.py. Le parcours controle presente ici est dans
app_etape3_conformite.py ; il ne fait pas appel a Ollama. Le brouillon est produit
par un gabarit conservant le signalement utilisateur et les references consultees.
Il ne constitue ni un diagnostic, ni une verification semantique du signalement.

## L3.1 — Graphe d'etats et transitions

```mermaid
flowchart TD
    A([Debut]) --> B[get_history : appel MCP]
    B --> C[get_open_tickets : appel MCP]
    C --> D[prepare_draft : contenu a relire]
    D --> E[human_approval : interrupt et sauvegarde SQLite]
    E -->|Refus explicite| F[reject]
    E -->|Approbation explicite| G[create_ticket : appel MCP avec jeton]
    F --> H([Fin])
    G --> H
```

StateGraph dans workflow_etape3.py ; etat : equipement, utilisateur, signalement,
historique, tickets ouverts, brouillon, decision, ticket et statut.
SqliteSaver conserve les checkpoints avec un thread_id unique par demande.
Command(resume=...) reprend la pause. Aucun effet de bord avant interrupt dans
le noeud d'approbation. La creation est idempotente cote serveur pour les reprises.

## L3.2 et L3.3 — Serveur et client MCP

serveur_mcp_etape3.py expose exactement :

- get_equipment_history(equipment_id)
- get_open_tickets(equipment_id)
- create_ticket(equipment_id, title, description, approval_token)

client_workflow_etape3.py utilise ClientSession sur le transport stdio reel.
Le processus serveur recoit une cle utilisateur secrete par son environnement.
Les appels verifient l'utilisateur actif et son droit sur l'equipement.
Le controleur reserve create_ticket a la reprise approuvee ; aucun outil de
creation ni jeton d'approbation n'est donne a un modele de langage.

## L3.4 et L3.5 — Brouillon, approbation et autorisations

Le controleur sauvegarde le brouillon avant la pause et en affiche le contenu
exact. Une confirmation distincte est requise. Le controleur verifie le
proprietaire du workflow et compare le brouillon relu avec l'etat persistant.

autorisation_etape3.py verifie cote serveur :

- la cle individuelle provisionnee localement et l'etat actif de l'utilisateur ;
- l'autorisation sur l'equipement et le droit de creation ;
- le proprietaire du jeton, sa validite et le contenu exact approuve ;
- l'unicite de l'approbation par utilisateur et workflow ;
- l'unicite du ticket par approbation, dans une transaction SQLite.

Le jeton aleatoire expire apres 10 minutes par defaut. Seule son empreinte est
stockee. Un rejeu identique avec un jeton valide renvoie le meme ticket.
Une nouvelle confirmation du meme contenu renouvelle le jeton sans changer
l'identifiant d'approbation et ne cree pas de second ticket pour ce workflow.
Deux workflows distincts peuvent creer deux tickets : le controle ne deduplique
pas des demandes differentes qui decriraient le meme incident.

Le nom du validateur provient de l'identite associee a la cle, et non d'un champ
libre dans le formulaire. Contenu, validateur et dates sont conserves.

## Mode local et limites d'identite

lancer_etape3_conformite.py est une operation d'administrateur local : il
provisionne une identite et conserve sa cle dans data/etape3_session_locale.json.
Le serveur ne conserve que l'empreinte de cette cle. data/ est ignore par Git.
Ne pas partager ce fichier, les bases ou leurs sauvegardes.

L'interface ecoute uniquement 127.0.0.1:8504. Tous les onglets de ce lancement
utilisent le meme operateur local. Ce n'est pas une authentification web OIDC,
ni une preuve d'identite civile. La securite suppose le lanceur, les processus,
le fichier de session et les fichiers SQLite accessibles aux seuls operateurs
de confiance. Une personne ayant le controle de ces fichiers peut modifier
les autorisations. Un deploiement multiutilisateur necessiterait une identite
verifiee, des sessions isolees et la protection de ces services.

L'ancien serveur et les anciennes interfaces restent des demonstrations
distinctes ; ils ne doivent pas etre presentes comme ce parcours controle.

## L3.6 — Validation et demonstration

Tests executes par l'utilisateur avec succes :

| Commande | Resultat | Portee |
|---|---|---|
| uv run python -m tests.test_workflow | 3 tests OK | Vrai LangGraph, services simules, pause persistante, approbation/refus |
| uv run python -m tests.test_mcp | 3 tests OK | Vrai MCP, outils, droits, contenu, proprietaire, expiration, idempotence |
| uv run python -m tests.test_workflow_mcp | 2 tests OK | Graphe et MCP reels, reprise, creation unique, refus et relecture |

Les bases et utilisateurs des tests sont temporaires. Les decisions humaines
sont simulees par les tests.

Parcours manuels observes dans les captures fournies par l'utilisateur :

- Preparation d'un brouillon avec historique INT-DEMO-002 et INT-DEMO-001 ;
  affichage en attente, sans creation de ticket.
- Rechargement du workflow par son identifiant apres l'actualisation demandee ;
  brouillon retrouve, toujours en attente. Le redemarrage complet du serveur
  n'a pas ete verifie manuellement ; la persistance avec un nouveau controleur
  et une nouvelle connexion est couverte par les tests automatises.
- Confirmation humaine par l'operateur local douaa, puis export JSON verifie :
  ticket TICKET-DEMO-c9ecc52d5ca346bdbae0f11d84cc5c62,
  approbation le 2026-12-28 a 08:09:43 UTC, creation a 08:09:46 UTC.
- Nouvelle demande, workflow 390999a940fe42b8b5e67d42047c9d09 : refus explicite ;
  l'interface affiche « Brouillon refuse. Aucun ticket cree pour ce workflow. »

L'absence de doublon lors d'un rejeu est verifiee automatiquement, pas par une
seconde creation manuelle observee. Les captures et le JSON exporte servent
de preuves de demonstration ; ils ne contiennent pas les cles utilisateur.

Demonstration manuelle :

1. Lancer `uv run python -m archive.etape3.lancer_etape3_conformite --user douaa`.
2. Saisir un signalement fictif et preparer le brouillon.
3. Noter l'identifiant du workflow ; constater le statut en attente.
4. Fermer puis relancer l'interface et charger cet identifiant.
5. Relire, cocher la confirmation et creer le ticket de demonstration.
6. Verifier l'identite et le contenu du ticket puis telecharger le JSON.
7. Sur un autre workflow, refuser et constater l'absence de creation.

Les tickets ouverts sont consultes avant preparation ; leur existence n'interdit
pas automatiquement une nouvelle demande. Aucune GMAO ni aucun equipement reel
n'est connecte et aucune action machine n'est executee.

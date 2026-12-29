# Organisation du projet

Les fichiers ont ete ranges sans supprimer les prototypes ni les donnees.
Les imports Python, les chemins des donnees, les sous-processus MCP et les tests
ont ete adaptes. Les quatre entrees courantes restent a la racine :
`lancer_maintidoc.py`, `app_maintidoc.py`, `bot_discord_etape4.py` et `cli.py`.

Toutes les commandes suivantes se lancent depuis la racine du projet.

```powershell
uv run python -m scripts.configurer_discord
uv run python -m scripts.diagnostic_photo
uv run python -m scripts.diagnostic_agent_photo
uv run python -m unittest discover -s tests -v
```

Les scripts d'entrainement s'executent avec `python -m scripts.training.NOM`.
L'ancien lanceur reste accessible avec :
`uv run python -m archive.etape3.lancer_etape3_conformite --user douaa`.
Le test manuel du serveur MCP historique reste accessible avec :
`uv run python -m tests.legacy.test_mcp_maintenance_integration`.

`data/` n'est pas deplace : les sessions, droits, tickets et documents restent
au meme emplacement. Ce dossier contient des secrets et ne doit pas etre publie.

## Correspondance des fichiers

| Avant | Apres |
|---|---|
| `GUIDE_DISCORD_ETAPE4.md` | `docs/GUIDE_DISCORD_ETAPE4.md` |
| `GUIDE_INTERFACE_UNIFIEE.md` | `docs/GUIDE_INTERFACE_UNIFIEE.md` |
| `NOTE_TECHNIQUE.md` | `docs/NOTE_TECHNIQUE.md` |
| `VALIDATION.md` | `docs/VALIDATION.md` |
| `VALIDATION_DISCORD_ETAPE4.md` | `docs/VALIDATION_DISCORD_ETAPE4.md` |
| `WORKFLOW_ETAPE3.md` | `docs/WORKFLOW_ETAPE3.md` |
| `agent_etape3.py` | `archive/etape3/agent_etape3.py` |
| `agent_mcp_maintenance.py` | `archive/etape3/agent_mcp_maintenance.py` |
| `app.py` | `archive/etape1/app.py` |
| `app_etape3.py` | `archive/etape3/app_etape3.py` |
| `app_etape3_conformite.py` | `archive/etape3/app_etape3_conformite.py` |
| `app_maintenance_demo.py` | `archive/etape3/app_maintenance_demo.py` |
| `autorisation_etape3.py` | `maintidoc/security/authorization.py` |
| `backend_etape4.py` | `maintidoc/api/backend.py` |
| `client_workflow_etape3.py` | `maintidoc/maintenance/client.py` |
| `comparer_rerankers_02.py` | `scripts/training/comparer_rerankers_02.py` |
| `comparer_rerankers_02_tokenizer_commun.py` | `scripts/training/comparer_rerankers_02_tokenizer_commun.py` |
| `completer_encodeur.py` | `scripts/training/completer_encodeur.py` |
| `configurer_discord_etape4.py` | `scripts/configurer_discord.py` |
| `diagnostic_agent_photo_etape4.py` | `scripts/diagnostic_agent_photo.py` |
| `diagnostic_photo_etape4.py` | `scripts/diagnostic_photo.py` |
| `discord_backend_etape4.py` | `maintidoc/messaging/discord_backend.py` |
| `documents_etape4.py` | `maintidoc/api/documents.py` |
| `entrainer_reranker_cpu.py` | `scripts/training/entrainer_reranker_cpu.py` |
| `identites_etape4.py` | `maintidoc/security/identities.py` |
| `lancer_etape3_conformite.py` | `archive/etape3/lancer_etape3_conformite.py` |
| `preparer_evaluation_02.py` | `scripts/training/preparer_evaluation_02.py` |
| `preparer_lot_reranker.py` | `scripts/training/preparer_lot_reranker.py` |
| `serveur_mcp_etape3.py` | `maintidoc/maintenance/server.py` |
| `serveur_mcp_maintenance.py` | `archive/etape3/serveur_mcp_maintenance.py` |
| `validation_tickets_demo.py` | `archive/etape3/validation_tickets_demo.py` |
| `verifier_backend_etape4.py` | `tests/test_backend.py` |
| `verifier_discord_etape4.py` | `tests/test_discord.py` |
| `verifier_identites_etape4.py` | `tests/test_identities.py` |
| `verifier_interface_unifiee.py` | `tests/test_unified_app.py` |
| `verifier_mcp_etape3.py` | `tests/test_mcp.py` |
| `verifier_mcp_maintenance.py` | `tests/legacy/test_mcp_maintenance_integration.py` |
| `verifier_parcours_etape3.py` | `tests/test_workflow_mcp.py` |
| `verifier_workflow_etape3.py` | `tests/test_workflow.py` |
| `web_client_etape4.py` | `maintidoc/web/backend_client.py` |
| `workflow_etape3.py` | `maintidoc/maintenance/workflow.py` |

## Retour arriere

L'installateur copie d'abord tous les fichiers remplaces ou deplaces dans
`data/sauvegardes_reorganisation/`. Il fournit un `restaurer.py` dans la sauvegarde.
Arreter les services, puis executer ce script depuis la racine du projet pour
retablir l'organisation precedente. Il refuse d'ecraser des fichiers modifies
apres la migration. Les dossiers vides peuvent etre conserves sans consequence.

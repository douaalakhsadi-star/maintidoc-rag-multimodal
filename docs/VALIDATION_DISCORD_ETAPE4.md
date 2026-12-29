# Etape 4 — Validation intermediaire du client Discord

## Integration observee

Le vrai bot Discord est connecte au backend FastAPI utilise aussi par
app_maintidoc.py. Le compte Discord de l'operateur est associe a l'identite
applicative douaa. Les reponses observees sont ephemeres.

| Essai manuel | Resultat observe dans les captures fournies |
|---|---|
| /start | Identite douaa reconnue, commandes affichees |
| /documents | Deux PDF autorises listes |
| /ask sans choix parmi plusieurs PDF | Clarification demandee, aucun PDF choisi arbitrairement |
| /ask avec document selectionne | Legende exacte de la figure 1, page 3, reference S1 et nom du PDF |
| /analyze avec une capture de figure | Correspondance proposee avec l'architecture Transformer, page 3, reference S1 |
| /history sur POMPE-DEMO-01 | Deux interventions fictives affichees |
| /create_ticket | Brouillon integral affiche et indication qu'aucun ticket n'est encore cree |
| Bouton de confirmation du brouillon | Ticket de demonstration confirme ; validateur douaa |
| /tickets | Ticket Discord et ticket Web retrouves dans la meme liste |
| Bouton Annuler sur une nouvelle demande | Confirmation d'annulation ; aucun ticket cree pour ce workflow |
| /history sur POMPE-INTERDITE | Refus explicite ; aucun historique retourne |

La photo testee provient d'un article scientifique. Cet essai ne valide pas la
reconnaissance d'un equipement industriel reel. La source visuelle est une
description generee : elle reste a verifier dans le PDF. Le controle structurel
des citations ne prouve pas la fidelite semantique de chaque affirmation.

## Tests automatises executes par l'utilisateur

- verifier_identites_etape4.py : 6 tests reussis.
- verifier_backend_etape4.py : 6 tests reussis, dont le parcours FastAPI/MCP.
- verifier_interface_unifiee.py : 12 tests reussis, dont la regression des legendes.
- verifier_discord_etape4.py : 12 tests reussis, avec interactions Discord simulees.

Les tests simules ne sont pas comptes comme des essais reseau avec Discord.
Les commandes slash /approve et /cancel sont couvertes automatiquement ; les
captures manuelles montrent les boutons correspondants, pas ces deux commandes.
Le refus d'un autre compte, l'expiration, le contenu modifie et l'idempotence
sont couverts par des tests automatises, pas tous par une demonstration manuelle
avec plusieurs comptes Discord reels.

## Incidents et limites

- Un premier jeton Discord a ete refuse. Une reconfiguration avec un nouveau
  jeton a permis la connexion effective du bot.
- La bibliotheque documentaire a ete temporairement indisponible. Ne pas
  attribuer une cause precise a cet incident sans diagnostic supplementaire.
- Un premier essai photo Web a retourne une erreur generique 503. Les composants,
  le parcours complet puis l'interface ont ensuite repondu. Cause non etablie.
- Identite Web attribuee localement ; aucune authentification Web multiutilisateur.
- Secrets dans data/etape4/, ignore par Git ; pas de chiffrement au repos ajoute.
- Historique et tickets exclusivement fictifs, aucune GMAO ni machine connectee.

## Reste a terminer avant de declarer l'etape 4 complete

1. Docker Compose complet, installation reproductible et essai depuis cet environnement.
2. Campagne d'environ 150 scenarios avec resultats observes, latences, citations,
   controles de securite, consommation de ressources et limites documentees.
3. Tests d'injection avec de vrais documents/modeles, en distinguant les
   controles deterministes des comportements probabilistes du modele.
4. Documentation finale utilisateur/technique et demonstration de soutenance.
5. Sauvegarde des ajouts dans Git et mise a jour du README principal.

Aucune mesure de performance ou garantie generale de securite n'est deduite
de ces quelques essais manuels.

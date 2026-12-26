# Correctif n°9 : cloture independante de la reference d'entree (26 decembre 2026)

Proposition de migration, non appliquee. Elle ne modifie ni code applicatif, ni routes API, ni garde-fous, ni cagnottes.

## Constat

- `football_quality_samples_with_closing_v1` ne cherchait une cloture que si `market_provider` existait.
- Dans `football_quality_samples_v1`, `market_provider` est le fournisseur du dernier snapshot 1X2 complet capte dans les 6 h avant la prevision (`LEAST(predicted_at, recorded_at)`).
- Pinnacle n'apparait dans `live_odds` qu'a partir du 26 novembre 2026. Hors Premier League, le premier snapshot arrive environ 117 a 126 h apres la prevision : pas de reference d'entree, donc pas de cloture, alors que des snapshots complets existent avant le coup d'envoi.

## Changement propose

Seule la CTE `closing` change : dernier snapshot Pinnacle 1X2 complet avec `predicted_at < captured_at < kickoff_at` et `captured_at >= kickoff_at - 15 minutes`, `odds > 1` et exactement 3 lignes. Colonnes, ordre et types de la vue inchanges. `football_quality_samples_v1` n'est pas touchee. Normalisation proportionnelle inchangee.

## Mesures en lecture seule (26 decembre 2026)

- 308 lignes dans la vue ; 85 clotures avec la nouvelle regle (20 aujourd'hui) : Premier League 23, Serie A 20, La Liga 19, Bundesliga 15, Ligue 1 8.
- Aucune des 20 clotures existantes n'est perdue ; l'ecart de log loss de cloture est de 0 et les horodatages sont identiques.
- Fenetres 15, 30 et 60 min : memes clotures (aucun snapshot entre 15 et 60 min).
- Sur les 83 clotures de la cohorte home-advantage-fix : ecart de log loss modele moins cloture de +0,0224 (IC approx. -0,0306 a +0,0754), Brier +0,0151 (IC -0,0207 a +0,0509). Non significatif, non valide. Aucune decision d'activation.
- Cotes de cloture : de 1,13 a 19,00, aucune cote <= 1, aucun doublon, surround de 1,0240 a 1,0351, capture entre 0,1 et 14,9 min avant le coup d'envoi.
- Plan d'execution de la regle : environ 440 ms pour la recherche de cloture (index `live_odds_event_market_provider_idx`).

## Garde-fous inchanges

`calibration_validated = false`, `CALIBRATION_BY_OUTCOME_ENABLED = False`, `BETS_ENABLED = False`, paris, paper-trading et alertes eteints, cagnottes Alpha et Beta a 1 000,00 (`bankroll_settings` et `virtual_bankroll_adjustments` inchangees).

## Limites

- La migration n'a pas ete appliquee ; la vue n'a pas ete creee avec la nouvelle definition. Le test a execute la meme logique en SELECT.
- Intervalles approximatifs (Student), matchs supposes independants.
- Pinnacle code en dur dans la regle de cloture.

## Retour arriere

Re-appliquer la definition precedente de la vue (voir l'en-tete de la migration).

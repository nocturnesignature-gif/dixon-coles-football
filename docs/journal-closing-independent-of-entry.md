# Correctif n°9 : cloture independante de la reference d'entree (26 decembre 2026)

Statut : **appliquee en production le 26 decembre 2026** (migration Supabase `closing_independent_of_entry`) et fusionnee dans `main` par la PR #49 (commit `1706e36`). Elle ne modifie ni code applicatif, ni routes API, ni garde-fous, ni cagnottes.

## Constat

- `football_quality_samples_with_closing_v1` ne cherchait une cloture que si `market_provider` existait.
- Dans `football_quality_samples_v1`, `market_provider` est le fournisseur du dernier snapshot 1X2 complet capte dans les 6 h avant la prevision (`LEAST(predicted_at, recorded_at)`).
- Pinnacle n'apparait dans `live_odds` qu'a partir du 26 novembre 2026. Hors Premier League, le premier snapshot arrive environ 117 a 126 h apres la prevision : pas de reference d'entree, donc pas de cloture, alors que des snapshots complets existent avant le coup d'envoi.

## Changement

Seule la CTE `closing` change : dernier snapshot Pinnacle 1X2 complet avec `predicted_at < captured_at < kickoff_at` et `captured_at >= kickoff_at - 15 minutes`, `odds > 1` et exactement 3 lignes. Colonnes, ordre et types de la vue inchanges. `football_quality_samples_v1` n'est pas touchee. Normalisation proportionnelle inchangee.

## Mesures avant application (lecture seule, 26 decembre 2026)

- 308 lignes dans la vue ; 85 clotures avec la nouvelle regle (20 avant).
- Fenetres 15, 30 et 60 min : memes clotures (aucun snapshot entre 15 et 60 min).
- Sur les 83 clotures de la cohorte home-advantage-fix : ecart de log loss modele moins cloture de +0,0224 (IC approx. -0,0306 a +0,0754), Brier +0,0151 (IC -0,0207 a +0,0509). Non significatif, non valide. Aucune decision d'activation.
- Cotes de cloture : de 1,13 a 19,00, aucune cote <= 1, aucun doublon, surround de 1,0240 a 1,0351, capture entre 0,1 et 14,9 min avant le coup d'envoi.
- Plan d'execution de la recherche de cloture : environ 440 ms (index `live_odds_event_market_provider_idx`).

## Verification apres application (26 decembre 2026)

- Schema : 48 colonnes, empreinte `f78ce90c...` identique a l'etat precedent.
- Clotures : 85 sur 308 lignes (Premier League 23, Serie A 20, La Liga 19, Bundesliga 15, Ligue 1 8). Les 20 clotures d'origine ont une log loss de cloture identique (empreinte `4a49fb8e...`) ; 20 references marche d'entree subsistent.
- Normalisation : somme des probabilites de cloture egale a 1,000000 sur toutes les lignes.
- Latence : lecture de la vue complete en 0,49 s avec le role `service_role` (limite de 8 s). La mesure precedente, 0,86 s, utilisait un autre role : les deux valeurs ne sont pas strictement comparables.
- Droits : inchanges (`authenticated` en lecture seule ; `service_role` et `postgres` complets).
- Ecart moyen modele moins cloture sur les 85 clotures : +0,0202 en log loss et +0,0138 en Brier. Descriptif, non valide, aucune decision d'activation.

## Garde-fous inchanges

`calibration_validated = false`, `CALIBRATION_BY_OUTCOME_ENABLED = False`, `BETS_ENABLED = False`, paris, paper-trading et alertes eteints, cagnottes Alpha et Beta a 1 000,00 (`bankroll_settings` et `virtual_bankroll_adjustments` : empreintes identiques avant et apres).

## Limites

- Intervalles approximatifs (Student), matchs supposes independants.
- Pinnacle code en dur dans la regle de cloture.
- Les routes `validation-health` et `matching-diagnostics` n'ont pas ete rappelees apres cette migration.

## Retour arriere

Re-appliquer la definition precedente de la vue (voir l'en-tete de la migration).

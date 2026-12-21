# Protocole de validation prospective : journal des changements

Document de traçabilité. Il décrit les règles d'évaluation en vigueur et consigne chaque changement de protocole avec sa date et son motif. Il ne modifie aucun code.

## Garde-fous inchangés

- `calibration_validated = false` : le modèle reste expérimental et non validé.
- `CALIBRATION_BY_OUTCOME_ENABLED = False`.
- Paris, paper-trading, alertes et génération de candidats désactivés.
- Cagnottes Alpha et Beta à 1 000,00, non modifiées (`bankrolls_touched = false`).
- Aucune reconstruction rétroactive des références marché.

## Règles d'évaluation en vigueur

- Une prévision par match et par modèle, enregistrée avant le coup d'envoi et jamais recalculée.
- Sélection de la prévision par match : la plus ancienne enregistrée avant le coup d'envoi (`earliest_recorded_pre_kickoff_forecast_v1`, décision du 20 décembre 2026). Elle est appliquée par `football_quality_summary_v1` et, depuis la migration du 21 décembre 2026, par `football_quality_samples_deduplicated_v1` (donc par `validation-health`).
- Référence marché (entrée) : dernier relevé Pinnacle 1X2 complet, capturé au plus tard à l'instant de la prévision et dans les 6 heures qui précèdent. Probabilités sans marge.
- Clôture (CLV) : dernier relevé 1X2 complet du même bookmaker, capturé après la référence d'entrée et avant le coup d'envoi.
- Identité des cotes : jointure via `paper_event_identity_links_v1` (vues qualité migrées le 16 décembre 2026).
- Cibles pré-enregistrées : 300 matchs distincts, 200 références marché, 200 clôtures, log loss <= 1,0986, Brier <= 0,6667. Les critères de stabilité restent à relire avant toute décision.

## Changement n°1 : horizon d'émission des prévisions

- **Date de décision :** 20 décembre 2026.
- **Entrée en vigueur :** 20 décembre 2026, 22 h 44 UTC (23 h 44 CET), au déploiement de la version 19 de `football-model-prospective-multi-league-v1`.
- **Avant :** une prévision est créée dès que le match entre dans les 14 jours, soit environ 13,4 à 13,6 jours avant le coup d'envoi (horizon codé dans `football-model-prospective-multi-league-v1`, version 18).
- **Après :** émission 5 jours avant le coup d'envoi, avec une fenêtre de 4 à 5 jours (minimum 4 jours).
- **Motif :** à 13 jours, les cotes Pinnacle et les liens d'identité n'existent pas encore. Sur les 42 prévisions émises du 13 au 20 décembre 2026, aucune ne pouvait recevoir de référence marché. À 3 à 5 jours, 62 matchs sur 63 avaient un lien et des cotes Pinnacle (relevé du 16 décembre 2026).
- **Règles inchangées :** règle d'entrée (fenêtre de 6 heures), règle de clôture et seuils de validation. La fenêtre de 6 heures n'est pas assouplie.
- **Cohortes :** les prévisions émises avant la date d'entrée en vigueur forment la cohorte « horizon 14 jours » et sont analysées séparément de la cohorte « horizon 5 jours ». Les nouvelles prévisions portent `features.protocol_horizon = 't5_window_4_5d_v1'`; les prévisions antérieures n'ont pas ce champ.

### Déploiement

- Version 19 de `football-model-prospective-multi-league-v1` (`verify_jwt = true`), déployée le 20 décembre 2026 à 22 h 44 UTC. Seuls changent la fenêtre de lecture des matchs (coup d'envoi entre maintenant + 4 jours et maintenant + 5 jours, au lieu de maintenant à maintenant + 14 jours) et l'ajout de `protocol_horizon` dans les métadonnées.
- Effet attendu : les matchs qui entrent dans la fenêtre du 21 au 29 décembre 2026 ont déjà une prévision de la cohorte « horizon 14 jours » (déduplication `already_predicted`), donc 0 prévision créée est normal sur cette période. La première nouvelle cohorte est attendue au passage du 30 décembre 2026 (16 matchs des 3 et 4 janvier 2027 au 20 décembre 2026, chiffre indicatif).
- Retour arrière : redéployer la fonction avec la fenêtre `gt(kickoff_at, now)` et `lt(kickoff_at, now + 14 jours)` et sans le champ `protocol_horizon`. Le code de la version 18 n'est pas archivé en fichier : il se déduit de la version 19 par ces deux changements.

### Limites connues

- Biais de ligue : les 19 références marché au 21 décembre 2026 (règle « plus ancienne ») sont toutes en Premier League, dont les cotes sont disponibles plus tôt. L'échantillon n'est pas représentatif.
- Sur ces 19 matchs, la log loss du modèle est de 0,871 contre 0,940 pour le marché (Brier 0,511 contre 0,560). Aucune conclusion n'en est tirée. Le chiffre du 20 décembre (0,946 contre 0,993 sur 23 matchs) reposait sur la prévision la plus récente et ne doit plus être utilisé.
- Un match annoncé moins de 4 jours avant le coup d'envoi, ou un passage quotidien manqué, ne reçoit pas de prévision dans la nouvelle fenêtre.
- Le relevé de cotes enregistré dans les métadonnées de chaque prévision (`prediction_odds_snapshot`) peut venir de n'importe quel bookmaker. Il n'alimente pas les vues qualité.

## Décision n°2 : alignement de la sélection de la prévision par match

- **Constat (20 décembre 2026) :** `football_quality_samples_deduplicated_v1`, et donc `validation-health`, retenait la prévision la plus récente par match, tout en conservant l'étiquette `earliest_recorded_pre_kickoff_forecast_v1`. `football_quality_summary_v1` retenait la plus ancienne.
- **Décision :** la règle cible est la prévision la plus ancienne.
- **Statut : appliquée le 21 décembre 2026**, par la migration `align_quality_dedup_earliest_forecast`. La vue est remplacée (`CREATE OR REPLACE VIEW`) avec les mêmes colonnes dans le même ordre. Seul le tri du rang change : `recorded_at, predicted_at, forecast_id` croissants, au lieu de `recorded_at DESC, forecast_id DESC`. Aucune table n'est modifiée.
- **Vues touchées :** `football_quality_samples_with_closing_v1` (donc `validation-health`) et `football_quality_metrics_by_cohort_v1`.
- **Effet mesuré sur les 305 matchs évalués :** log loss 1,0338 puis 1,0046, Brier 0,6185 puis 0,6000, références marché 23 puis 19 (toutes Premier League). Les 19 références ont chacune une clôture valide, soit 19 clôtures sur 200 requises (calcul restreint aux 19 matchs, sans passer par la vue complète, dont la lecture dépasse le délai). La vue concorde avec `event_rank = 1` sur les 305 matchs. La prévision retenue change pour 141 matchs, qui ont plusieurs prévisions avant le coup d'envoi (464 prévisions au total).
- **Correction :** les 23 références marché citées jusqu'au 20 décembre 2026 venaient de la prévision la plus récente. Selon la règle pré-enregistrée, il y en a 19.
- **Retour arrière :** ré-appliquer la définition précédente de la vue avec `ORDER BY recorded_at DESC, forecast_id DESC` dans le calcul de `forecast_rank`.

## Incident n°1 : collecte des cotes (21 décembre 2026)

- **Constat :** `api/sync-odds.py` lisait `football_events_v4` avec un tri croissant et une limite fixe de 1 000 lignes, sans pagination ni filtre en base. Sur 1 475 lignes, 1 004 étaient passées : la liste à traiter s'érodait à mesure que les matchs se jouaient. Aucune ligne miroir `the_odds_api` n'avait été créée après le 13 décembre 2026. Ces lignes sont requises pour les liens `paper_event_identity_links_v1`. La collecte Pinnacle horaire de Supabase fonctionnait, mais couvrait seulement la Premier League. L'analyse est déduite des données et des effets observés, non d'une trace directe de la route.
- **Correctif :** PR #29, fusionnée le 21 décembre 2026 (commit `0879eaf`). Seul `api/sync-odds.py` change : filtre en base des matchs `football_data_org` actifs à venir sous 14 jours, pagination par 500, réponse `ok:false`, `no_upcoming_fixtures` et HTTP 502 si zéro match. Risque connu : un workflow en échec lors d'une vraie pause sans match à venir.
- **Effet observé :** après un déclenchement manuel le 21 décembre 2026 vers 11 h 30 UTC, des lignes `the_odds_api` ont été créées pour six ligues (Premier League 21, Championship 12, Serie A 10, Ligue 1 8, Primera Division 9, Primeira Liga 2). Les relevés Pinnacle couvraient 63 événements sur 90 minutes. Le statut du workflow et le code HTTP de la route n'ont pas pu être lus.
- **Liens à venir :** sur les matchs des 14 jours suivants, 74 sont liés sur 110. Les autres ne sont pas encore listés par l'API de cotes et seront liés aux passages suivants.
- **Conséquence :** les estimations de délai avant d'atteindre les seuils restent suspendues jusqu'à confirmation de la collecte sur plusieurs jours. Aucune référence marché n'est reconstruite rétroactivement.

## Points ouverts

- Source du tableau de bord CLV (`clv-analytics.py`), vide alors que 19 paires existent dans les vues (23 avant l'alignement de la décision n°2).
- Secret en clair dans `football-prospective-pipeline-v1` (code et commande planifiée) : à déplacer dans un secret Supabase et à renouveler.
- Contenu des workflows `check-alerts`, `paper-bot-loop` et de l'étape `daily-recap` : à relire pour confirmer qu'ils respectent la désactivation des alertes et du paper-trading.
- Confirmer le déploiement Vercel du correctif de `sync-odds` et le passage quotidien du 22 décembre 2026 (6 h UTC).

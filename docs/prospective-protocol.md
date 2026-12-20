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
- Sélection de la prévision par match (règle cible, décision du 20 décembre 2026) : la plus ancienne enregistrée avant le coup d'envoi (`earliest_recorded_pre_kickoff_forecast_v1`). `football_quality_summary_v1` fait référence.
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

- Biais de ligue : 19 des 23 références marché au 20 décembre 2026 concernent la Premier League, dont les cotes sont disponibles plus tôt. L'échantillon n'est pas représentatif.
- Sur ces 23 matchs, la log loss du modèle est de 0,946 contre 0,993 pour le marché. Aucune conclusion n'en est tirée.
- Un match annoncé moins de 4 jours avant le coup d'envoi, ou un passage quotidien manqué, ne reçoit pas de prévision dans la nouvelle fenêtre.
- Le relevé de cotes enregistré dans les métadonnées de chaque prévision (`prediction_odds_snapshot`) peut venir de n'importe quel bookmaker. Il n'alimente pas les vues qualité.

## Décision n°2 : alignement de la sélection de la prévision par match

- **Constat (20 décembre 2026) :** `football_quality_samples_deduplicated_v1`, et donc `validation-health`, retient la prévision la plus récente par match, tout en conservant l'étiquette `earliest_recorded_pre_kickoff_forecast_v1`. `football_quality_summary_v1` retient la plus ancienne. Sur les mêmes 305 matchs, cela donne 1,0338 / 0,6185 (validation-health) contre 1,005 / 0,600 (page publique) en log loss / Brier.
- **Décision :** la règle cible est la prévision la plus ancienne. La vue dédupliquée et `validation-health` seront alignées dans une PR ou une migration dédiée, après confirmation. Aucune vue n'est modifiée par cette documentation. Statut au 20 décembre 2026 : non appliquée.

## Points ouverts

- Source du tableau de bord CLV (`clv-analytics.py`), vide alors que 23 paires existent dans les vues.
- Secret en clair dans `football-prospective-pipeline-v1` (code et commande planifiée) : à déplacer dans un secret Supabase et à renouveler.
- Contenu des workflows `check-alerts`, `paper-bot-loop` et de l'étape `daily-recap` : à relire pour confirmer qu'ils respectent la désactivation des alertes et du paper-trading.

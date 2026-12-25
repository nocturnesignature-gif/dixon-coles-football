# Audit de /api/train-new-leagues et PR #44 (25 décembre 2026)

Document de traçabilité, complémentaire de `docs/prospective-protocol.md`. Audit en lecture seule ; seul le correctif de la PR #44 modifie du code.

## Garde-fous inchangés

- `calibration_validated = false`.
- `CALIBRATION_BY_OUTCOME_ENABLED = False`.
- `BETS_ENABLED = False`.
- Paris, paper-trading et alertes désactivés.
- Cagnottes Alpha et Beta à 1 000,00 (`bankrolls_touched = false`).

## Constat

- `api/gateway.py` ne liste pas `/api/train-new-leagues` dans `MODULES` : la requête va vers `api/index.py`, dont le handler n'avait aucun contrôle d'accès.
- Un GET non signé déclenchait, avec les secrets du serveur, `backfill-multi-league-history-v1` puis `train-dixon-coles-candidates-v2` (délai de 120 s chacun), avant la lecture de `PROSPECTIVE_MODEL_IDS_JSON` et de `PROSPECTIVE_WRITES_ENABLED`. Ce drapeau ne commandait que le paramètre `persist` de la dernière étape (`football-model-prospective-multi-league-v1`).
- Appelants : aucun trouvé. La recherche de code sur le dépôt ne renvoie que le handler et la documentation ; `vercel.json` et les workflows `backfill-history.yml`, `run-prospective-generation.yml` et `test-prospective-generation.yml` ne l'appellent pas.
- Non établi : ce que la collecte et l'entraînement écrivent (fonctions Supabase non lues), la valeur de `PROSPECTIVE_WRITES_ENABLED` et la présence des variables sur Vercel (accès refusé), et la fin de `api/index.py` (lecture tronquée).

## Correctif : PR #44 (commit de fusion `b4838c7`)

- Seul `api/gateway.py` change. `train_new_leagues_authorized()` accepte `x-sync-secret` égal à `SYNC_SECRET`, ou `Authorization: Bearer` égal à `CRON_SECRET`, par comparaison à temps constant. Refus si aucun secret n'est configuré.
- En tête de `dispatch()`, la route renvoie 403 `{ok:false, error:'unauthorized'}` sans secret valide, avant tout appel à Supabase.
- `api/index.py` n'est pas modifié. Les autres routes et le comportement avec un jeton valide sont inchangés.
- Retour arrière : annuler le commit.

## Limites

- Code non exécuté avant fusion.
- Déploiement Vercel non vérifié : la connexion est refusée pour l'équipe `diabyyaakouba-5710`. Le 403 en production n'est pas confirmé.

## Points ouverts liés

- Rejeter les appels non signés de `/api/sync-odds` après lecture des journaux Vercel.
- Diagnostiquer le HTTP 502 de `quality.html`.
- Décider du statut des deux candidats périmés de `strategy_candidates`.

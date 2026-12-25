# Protocole de validation prospective : journal des changements

Document de traçabilité. Il décrit les règles d'évaluation en vigueur et consigne chaque changement de protocole avec sa date et son motif. Il ne modifie aucun code.

## Garde-fous inchangés

- `calibration_validated = false` : le modèle reste expérimental et non validé.
- `CALIBRATION_BY_OUTCOME_ENABLED = False`.
- Paris, paper-trading, alertes et génération de candidats désactivés. Pour `paper-bot-loop`, la désactivation est explicite dans le code depuis la PR #33 (voir Incident n°3). Pour `/api/forecasts`, `BETS_ENABLED = False` depuis la PR #35 : `bets` reste vide.
- Cagnottes Alpha et Beta à 1 000,00 (`bankrolls_touched = false` au sens d'un solde inchangé). Deux positions virtuelles existent depuis le 14 novembre 2026, annulées et remboursées (voir Incident n°3).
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

## Audit n°1 : tableau de bord CLV (21 décembre 2026)

- **Constat :** `index.html` n'affichait que le champ `summary` de `/api/clv-analytics`, qui regroupe les paires de cotes rattachées à une prévision protégée éligible. Seules 10 prévisions sur 580 sont `eligible` (570 sont `unverified`) et 4 des 10 ont un historique de cotes : le tableau était donc vide. Son message disait que les clôtures n'étaient pas collectées, ce qui est inexact : `historical_match_odds` contient 612 lignes de clôture sur 195 matchs et la route admet 534 paires prix/clôture sur 174 matchs.
- **Nature de la mesure :** ces 534 paires comparent la première cote capturée à la dernière cote de clôture collectée, par marché et par bookmaker (17 bookmakers pour les cotes initiales, 9 pour les clôtures). C'est une variation de cote descriptive, pas un CLV de modèle : les clôtures sont des étiquettes de collecte, non vérifiées. Elle diffère de la règle du protocole (Pinnacle, relevé 1X2 complet, fenêtre de 6 heures) et ne doit pas être confondue avec les 19 références marché et les 19 clôtures des vues qualité. Une formulation antérieure de ce journal (« 19 paires existent dans les vues ») mélangeait ces deux mesures.
- **Correctifs :** PR #31, fusionnée le 21 décembre 2026 (commit `2e8d516`). `api/clv-analytics.py` lit la vue `clv_pair_audit_enriched_v1` avec le tri `event_id, market, bookmaker`, clé unique sur les 534 lignes, ce qui évite les doublons et les lignes sautées entre pages de 500. `index.html` affiche la variation de cote historique et, séparément, les paires rattachées à une prévision protégée, avec un libellé exact.
- **Limites :** code non exécuté avant fusion. Le tableau de bord du 24 décembre 2026 affiche la variation de cote historique (543 paires admissibles, 0 rattachée à une prévision protégée) : la PR #31 est donc déployée sur l'URL de déploiement consultée. Le message du bloc « Mouvements de marché » sur la collecte des clôtures n'a pas été modifié.

## Incident n°2 : jeton en clair dans le pipeline (21 décembre 2026)

- **Constat :** la fonction `football-prospective-pipeline-v1` (version 2, `verify_jwt = false`) comparait le paramètre d'URL `?token=` à une constante écrite dans son code. La tâche `pg_cron` n°11 (`football-prospective-pipeline-5min`, toutes les 5 minutes) transmettait ce même jeton dans l'URL. La fonction ne fait que lire (événements proches du coup d'envoi, cotes Pinnacle de clôture, décomptes de calibration) avec la clé de service, sans rien écrire. La valeur du jeton n'est pas reproduite ici et n'a pas été trouvée dans le dépôt GitHub. Elle est apparue dans des sorties d'outils lors de l'audit : le jeton est réputé compromis.
- **Correctif :** version 3 de la fonction, déployée le 21 décembre 2026 vers 21 h 12 UTC. La constante est supprimée. L'accès se fait comme dans `live-forecast-shadow-v1` : en-tête `x-sync-secret` égal à `SYNC_SECRET`, ou clé de service en `Bearer`. `verify_jwt` reste à `false`. Le reste du code est identique. La tâche n°11 appelle désormais la fonction sans `?token=`, avec l'en-tête `x-sync-secret` lu dans le Vault (`sync_secret`). L'ancien jeton est refusé depuis le déploiement.
- **Vérification :** le passage de 21:15 UTC a réussi en HTTP 200 avec la nouvelle authentification, sans réponse 401 observée dans les 20 minutes précédentes.
- **Résidu :** l'ancien texte de commande reste dans l'historique `cron.job_run_details`. Il est inoffensif puisque le jeton est révoqué.
- **Retour arrière :** nouveau déploiement. Ne pas redéployer la version 2, qui contient le jeton.
- **Traçabilité :** consigné par la PR #32, fusionnée le 21 décembre 2026 (commit `abfe82d`), avec l'audit n°1.

## Incident n°3 : garde-fou de paper-bot-loop (21 décembre 2026)

- **Constat :** `api/paper-bot-loop.py` ne vérifiait pas l'état de validation. Seuls l'authentification (`CRON_SECRET` ou jeton administrateur) et le filtre `match_already_started` limitaient la création de positions virtuelles (3 au plus par appel), à partir des `strategy_candidates` au statut `eligible`. Deux candidats périmés sont dans ce statut (Serie A et Bundesliga, matchs du 8 novembre 2026, créés le 14 novembre 2026). Aucune tâche `pg_cron` n'appelle la route. `vercel.json` la planifie à 8 h UTC sous la clé `schedules` et non `crons` : l'exécution n'est pas confirmée. Le workflow GitHub du même nom lance `python api/paper-bot-loop.py`, qui ne démarre aucun serveur.
- **Historique :** le 14 novembre 2026 à 21:18 UTC, deux positions de 100,00 ont été placées sur des matchs déjà commencés (Alpha, cote 2,07 ; Beta, combiné de cote 3,8709). Elles ont été annulées à 23:11:54 UTC par un audit temporel, avec remboursement et `profit_loss = 0`. `paper_position_settlements_v1` est vide. Les deux cagnottes valent 1 000,00, sans exposition ouverte, avec `realized_pnl = 0`.
- **Correctif :** PR #33, fusionnée le 21 décembre 2026 (commit `5977dd3`). Seul `api/paper-bot-loop.py` change : `PAPER_TRADING_ENABLED = False` et retour HTTP 200 `paper_trading_disabled` (`writes: 0`) au début de la vue, avant l'authentification propre à la vue et avant tout accès à la base. Retour arrière : remettre l'indicateur à `True` ou annuler le commit.
- **Correction du 24 décembre 2026 :** via `api/gateway.py`, `install_settlement` (`src/paper_settlement.py`) installe un `before_request` qui s'exécute avant la vue. Il vérifie l'authentification (401 sans jeton valide), puis appelle la fonction `settle_open_paper_positions_v1` (50 positions ouvertes au plus). Avec un jeton valide, ce règlement passe donc avant `paper_trading_disabled`. Aucune position n'est ouverte, donc il n'a rien à régler. Sans jeton valide, la réponse est un 401 et non `paper_trading_disabled`. La formulation initiale de ce journal (« avant toute authentification ») était inexacte via la passerelle.
- **Limites :** code non exécuté avant fusion ; déploiement Vercel non vérifié. `api/paper-bot.py` et `src/paper_settlement.py` ont été relus le 24 décembre 2026 (voir Audit n°2).
- **Écart expliqué (25 décembre 2026) :** `initial_bankroll = 10000` n'est jamais modifié par les fonctions SQL lues ; `current_bankroll = 1000,00` résulte de 4 ajustements manuels enregistrés dans `virtual_bankroll_adjustments` (motif « Modification manuelle de la cagnotte »), absents de `paper_bot_activity_log`. Le 14 novembre 2026 : Beta 10 000 vers 100 (23:55 UTC) et Alpha 10 000 vers 100,00 (23:56). Le 21 novembre 2026 : Beta 100 vers 1 000,00 (14:04:10) et Alpha 100,00 vers 1 000,00 (14:04:18). Les `updated_at` des portefeuilles correspondent au dernier ajustement. Aucun ajustement depuis le 21 novembre 2026. Ces ajustements correspondent à `paper_bot_set_available_v1` ; la fonction ne trace pas l'appelant, donc l'auteur exact n'est pas établi.
- **Positions annulées (25 décembre 2026) :** les deux positions du 14 novembre 2026 ont le statut `cancelled`, leurs 3 jambes aussi (résultat `invalid_temporal_entry`). Le journal `paper_bot_activity_log` contient deux lignes `rejection` du `run_id` `temporal-repair-v1` (motif `match_already_started`, `prospective_evidence: false`, `refunded_virtual_stake: 100.0`), datées du 14 novembre 2026 à 23:11:54 UTC.

## Audit n°2 : routes, collecte des cotes et affichage Winamax (24 décembre 2026)

Lecture seule, sans écriture ni modification de garde-fou.

- **Routes d'écriture du paper-trading :** `/api/paper-bot/simulate` renvoie 503 (`execution_disabled_pending_transactional_engine`) et le statut affiche `execution_enabled = False` en dur. Un POST sur `/api/paper-bot`, avec le jeton administrateur, appelle `paper_bot_set_available_v1` et peut modifier le solde disponible d'un portefeuille : c'est le seul chemin d'écriture de solde trouvé. L'hypothèse selon laquelle il expliquerait l'écart `initial_bankroll` / `current_bankroll` est appuyée par l'audit n°3.
- **Exposition des routes :** `api/gateway.py` n'authentifie rien. Elle bloque seulement `/api/check-alerts` (réponse `alerts_disabled`) et les écritures sur `/api/bets`. `/api/sync-odds` (GET, écrit en base et consomme le quota The Odds API) n'a aucun contrôle d'accès. `/api/train-new-leagues` est absente de `MODULES`, donc routée vers `index`, dont le handler n'a aucun contrôle visible et appelle les fonctions de backfill, d'entraînement et de prévision avec les secrets du serveur. Ces routes n'ont pas été testées. `sync-fixtures`, `sync-scores`, `capture-closing-odds`, `generate-forecasts` et `collect-the-odds-api-pinnacle` n'ont pas été lues.
- **Appelants de `/api/sync-odds` :** le workflow `daily-odds-and-prospective.yml` (6 h UTC) envoie `x-sync-secret`, que la route ne vérifie pas ; les entrées `sync-odds` (`*/15 10-21 * * *`) et `sync-odds-pre-forecast` (5 h 45 UTC) de `vercel.json` n'envoient aucun jeton visible (clé `schedules`, exécution non confirmée) ; le workflow manuel `sync-odds.yml` appelait la route par `curl` sans en-tête jusqu'à la PR #39 (25 décembre 2026) et envoie désormais `x-sync-secret`.
- **Affichage Winamax :** les cotes Winamax de la page viennent de la table `display_odds_v1` (bookmaker `winamax_fr`, filtre de 24 heures sur `captured_at`), écrite par `api/sync-odds.py` (`save_display_odds`), et non de `live_odds`. Au 24 décembre 2026 : 546 lignes, 182 matchs, 252 lignes sur 24 heures, dernier relevé à 11 h 16 UTC. `captured_at` est l'heure du passage et l'upsert l'écrase : le nombre d'heures distinctes ne mesure pas la cadence des passages.
- **Collecte `live_odds` :** la tâche `pg_cron` n°7 `sync-live-odds-hourly` appelle la fonction `sync-live-odds` (version 7), qui traite un `sport_key` et un `provider` par appel ; `captured_at` est l'heure du fournisseur. Pinnacle, unibet_fr, unibet_se et leovegas_se sont actifs au 24 décembre 2026. Dans `live_odds`, `winamax_fr`, `winamax_de` et neuf autres fournisseurs se sont arrêtés le 14 décembre 2026 vers 16 h 30 UTC, plusieurs apparus le même jour vers 12 h 30 UTC : appels ponctuels probables, non démontré. Les huit tâches `pg_cron` sont actives, sans échec depuis le 21 décembre 2026.
- **Lignes `the_odds_api` :** l'upsert sur `football_events_v4` ne modifie pas `fetched_at`. Les comptages par jour (66, 15 et 5 les 21, 22 et 23 décembre 2026) mesurent de nouveaux matchs insérés, pas des passages. L'absence de ligne à 6 h UTC le 22 décembre 2026 ne prouve donc pas que le passage n'a pas eu lieu.
- **`daily-recap` :** la route existe dans `api/index.py` et la passerelle y envoie les chemins absents de `MODULES`. Elle exige `NTFY_TOPIC` et envoie une notification ntfy. La cause d'un éventuel échec du workflow quotidien n'est pas établie.
- **Calibration :** `src/calibration.py` renvoie les probabilités brutes normalisées ; `CALIBRATION_BY_OUTCOME_ENABLED = False` se trouve dans `src/calibration_by_outcome.py`. `calibration_validated = false` est un littéral répété dans plusieurs API, sans source unique. `api/strategies.py` annonce `calibration_applied: True` alors que rien n'est calibré.

## Audit n°3 : cagnottes, fonctions SQL et candidats (25 décembre 2026)

Lecture seule de la base, sans écriture ni migration. Les lectures de `strategy_candidates` et des paramètres ont eu lieu le 25 décembre 2026 ; les autres le 24 décembre 2026.

- **`paper_bot_set_available_v1` (non `SECURITY DEFINER`) :** valide les entrées (montant entre 0 et 1 000 000 000 avec deux décimales, motif de 1 à 500 caractères), verrouille le portefeuille, applique l'idempotence par `request_id`, refuse si `current_bankroll` a changé (`bankroll_changed_refresh_required`), insère une ligne dans `virtual_bankroll_adjustments` puis met à jour `current_bankroll` et `updated_at`. Elle ne touche ni `initial_bankroll`, ni `open_exposure`, ni `realized_pnl`, et ne lit aucun garde-fou. Seul le jeton administrateur de `/api/paper-bot` protège son accès côté API.
- **`create_paper_position_atomic` (`SECURITY DEFINER`) :** ouvre une position après contrôles : candidat `eligible`, créé avant le coup d'envoi, cote relevée depuis 12 heures au plus, événement vérifié et programmé, prévision `eligible` enregistrée avant le coup d'envoi, écart modèle/marché d'au moins 0,03, plafond de mise (le plus petit de la cagnotte, `max_stake_fraction` et 0,5 % du capital total pour un single, 0,25 % pour un combo) et plafond d'exposition (2 % ou 1 % du capital total). Elle écrit la position, ses jambes, un ajustement `paper_position_opened:` et une ligne `decision`. Elle ne lit ni `calibration_validated`, ni `CALIBRATION_BY_OUTCOME_ENABLED`, ni `PAPER_TRADING_ENABLED` : seule la couche API empêche l'ouverture.
- **`settle_open_paper_positions_v1` et `settle_paper_position_v1` (`SECURITY DEFINER`) :** le règlement en lot traite 100 positions ouvertes au plus (50 par défaut) sous verrou consultatif. Le règlement d'une position exige un résultat `FINISHED` vérifié (`football_data_org`, score du temps réglementaire cohérent, coup d'envoi et équipes concordants), sinon la position reste `pending` avec une raison. Il écrit un règlement dans `paper_position_settlements_v1`, met à jour jambes, position et cagnotte, puis journalise. Toute exception est journalisée en `rejected`.
- **Chemins d'écriture de `current_bankroll` :** `paper_bot_set_available_v1`, `create_paper_position_atomic` (mise réservée) et `settle_paper_position_v1` (versement). Seul le premier a été exécuté depuis la réparation du 14 novembre 2026.
- **Compteurs au 24 décembre 2026 :** 2 positions (toutes `cancelled`), 3 jambes (toutes `cancelled`), 0 règlement, 2 lignes de journal d'activité, 4 ajustements, 2 portefeuilles, 2 candidats. Aucune autre position à analyser.
- **Candidats `eligible` périmés :** `bdeca1b4-3abc-4b0e-989a-a6759ef37e99` (AC Monza - Atalanta BC, Serie A, coup d'envoi le 8 novembre 2026 à 14:00 UTC, sélection `away`, cote 2,07 relevée le 3 novembre, probabilités 0,6487 et 0,4685) et `f7444978-6b42-4f2d-8c11-9a2176ea5766` (1. FC Köln - Bayer 04 Leverkusen, Bundesliga, coup d'envoi le 8 novembre 2026 à 14:30 UTC, sélection `away`, cote 1,87 relevée le 7 novembre, probabilités 0,6671 et 0,5185). Créés le 14 novembre 2026 à 21:18 UTC, soit six jours après les matchs. Les deux prévisions liées ont l'éligibilité `unverified`. Les matchs sont `finished` et vérifiés. Aucune jambe active ne les utilise ; leur statut n'a pas été modifié.
- **Paramètres :** `bankroll_settings` (1 ligne, mise à jour le 25 octobre 2026) : `initial_bankroll_units = 100`, `base_stake_units = 1`. `strategy_filters` (1 ligne, `paper-bot-edge-4-5`, active) : `min_edge = 0,045`, `kelly_fraction = 0,25`, `max_stake_fraction = 0,01`, marchés `home`, `draw`, `away`, sans filtre de compétition. Alpha et Beta sont actifs avec `max_stake_fraction = 0,01`.
- **Tables :** 23 tables du schéma `public` sont vides, dont `bet_history`, `bet_tracker`, `predictions`, `prediction_snapshots`, `strategy_decisions`, `combo_recommendations`, `auto_cashout_rules` et `paper_position_settlements_v1`. `bet_alerts` (11 lignes) et `odds_alerts` (2 239 lignes) n'ont pas été lues.

## Correctifs n°4 et n°5 : PR #35 et PR #36 (24 décembre 2026)

- **PR #35 (commit `6674707`) :** seul `api/forecasts.py` change. `BETS_ENABLED = False` : `bets` reste vide et `suggested_stake_fraction` n'est plus calculé. L'échec de lecture de `display_odds_v1` ou de `live_odds` est journalisé et la réponse ajoute `display_odds_status` et `bets_status` (`disabled_pending_validation`). `calibration.method` vaut `raw_probabilities_no_calibration`, car l'ancienne étiquette `per_outcome_logistic` était inexacte.
- **PR #36 (commit `f6ed5b0`) :** seul `api/sync-odds.py` change. Chaque appel est classé `sync_secret_valid`, `cron_secret_valid`, `credential_invalid` ou `unsigned` et journalisé avec le User-Agent tronqué à 80 caractères. Aucun secret n'est journalisé, aucune requête n'est rejetée et la réponse est inchangée.
- **Limites :** code non exécuté avant fusion ; déploiement Vercel non vérifié. `index.html` ne lit ni `calibration.method`, ni `bets`, ni les nouveaux champs. La copie du handler dans `api/index.py` conserve l'ancienne étiquette (fichier non modifié, lecture tronquée).
- **Retour arrière :** annuler le commit concerné.

## Correctif n°6 : workflow manuel sync-odds.yml (25 décembre 2026)

- **PR #39 (commit `082ee27`) :** seul `.github/workflows/sync-odds.yml` change. Le workflow envoie l'en-tête `x-sync-secret` (secret GitHub `SYNC_SECRET`) et échoue avec `Missing GitHub secret SYNC_SECRET` si le secret est vide. Déclenchement manuel, URL, délai et contrôle de la réponse sont inchangés. Le secret n'est pas affiché.
- **Effet attendu :** la route ne vérifie pas l'en-tête ; avec la journalisation de la PR #36, les appels de ce workflow sont classés `sync_secret_valid` au lieu de `unsigned`.
- **Limites :** workflow non exécuté ; l'existence du secret `SYNC_SECRET` dans le dépôt n'a pas été vérifiée (le workflow quotidien le requiert aussi).
- **Retour arrière :** annuler le commit.

## Correctif n°7 : étiquette de sélection de la qualité (25 décembre 2026)

- **PR #41 (commit `c980307`) :** `api/quality.py` et `quality.html` changent ensemble. `POLICY` et le texte de la page passent de `latest_recorded_pre_kickoff_forecast_v1` à `earliest_recorded_pre_kickoff_forecast_v1`, car la route lit `football_quality_samples_deduplicated_v1`, qui retient la prévision la plus ancienne depuis le 21 décembre 2026. La page rejette toute autre valeur : les deux fichiers doivent changer ensemble. Aucun calcul, filtre ni garde-fou n'est modifié.
- **Limites :** code non exécuté avant fusion ; déploiement Vercel non vérifié. **Retour arrière :** annuler le commit.
- **Périmètre du bilan à 98 matchs (lecture seule du 25 décembre 2026) :** `api/quality.py` ne garde que les versions suffixées `-home-advantage-fix-v1`, après le dédoublonnage. Sur 307 matchs retenus, 98 ont une prévision retenue post-correctif (log loss 0,9752, Brier 0,5798, 20 références marché) et 209 une autre version (log loss 1,0180, Brier 0,6094, aucune référence marché). Les moyennes pondérées redonnent 1,004 et 0,600. Parmi les 209, 98 ont aussi une prévision post-correctif, plus récente et non retenue par la règle « plus ancienne ». Les deux périmètres ne se comparent pas directement.
- **HTTP 502 de `quality.html` :** non diagnostiqué. La page appelle en parallèle `/api/prediction-quality`, `/api/validation-health`, `/api/matching-diagnostics` et `/api/model-shadow-comparison` ; l'un d'eux échoue. La route qualité renvoie 502 sur erreur ou délai de lecture Supabase (30 s par requête). Journaux Vercel non lus : la connexion est refusée pour l'équipe `diabyyaakouba-5710`.

## Points ouverts

- Vérifier le déploiement Vercel des PR #33 (réponse `paper_trading_disabled`), #35 (`bets_status`, `display_odds_status`) et #36 (lignes de journal), puis lire les journaux Vercel de `/api/sync-odds` pour obtenir la répartition des appelants.
- Rejeter, dans une PR séparée, les appels non signés de `/api/sync-odds` après lecture des journaux. Le workflow manuel `sync-odds.yml` envoie désormais `x-sync-secret` (PR #39) ; les entrées `schedules` de `vercel.json` n'envoient aucun jeton visible.
- Contrôler l'accès de `/api/train-new-leagues` (routes vers `index`, sans contrôle visible) après avoir vérifié qu'aucun appelant automatique n'existe ; lire les autres routes de la passerelle.
- Faire passer la désactivation de `paper-bot-loop` avant le hook de règlement de la passerelle, si un blocage complet est voulu (correction du 24 décembre 2026 de l'incident n°3).
- Décider du statut des deux candidats périmés de `strategy_candidates` (restés `eligible`, sans jambe active) : aucune modification n'a été faite.
- Décider si un contrôle côté base (indicateur de paper-trading ou de validation) est voulu dans `create_paper_position_atomic`, qui n'en lit aucun.
- Lire `bet_alerts` et `odds_alerts` pour confirmer l'absence d'alerte récente.
- Lire la fin de `api/index.py` (lecture tronquée) et aligner l'étiquette `method` de sa copie du handler ; corriger `calibration_applied: True` dans `api/strategies.py`.
- Identifier ce qui a arrêté les relevés `live_odds` de dix fournisseurs le 14 décembre 2026 ; lire l'historique des exécutions du workflow `daily-odds-and-prospective.yml`.
- Vérifier si Vercel exécute la clé `schedules` de `vercel.json`.
- Rétablir la connexion Vercel (équipe `diabyyaakouba-5710`, tous les projets), puis lire les journaux des quatre routes appelées par `quality.html` pour établir la cause du HTTP 502 et vérifier le déploiement de la PR #41.
- 570 prévisions sur 580 sont `unverified` : cause à établir.
- Message du bloc « Mouvements de marché » de `index.html` sur la collecte des clôtures : à revoir.
- Défaut ancien de `football-prospective-pipeline-v1` : le décompte des prévisions uniques utilise `r.event_id`, non sélectionné (au plus 1 par modèle). Sans effet tant que la calibration est désactivée. L'utilité de la tâche n°11 est à reconsidérer.

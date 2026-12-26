-- Regle de cloture independante de la reference marche d'entree.
-- APPLIQUEE en production le 26 decembre 2026 (migration Supabase
-- closing_independent_of_entry), puis fusionnee dans main (commit 1706e36).
-- Remplace football_quality_samples_with_closing_v1 (CREATE OR REPLACE VIEW).
-- Memes 48 colonnes, meme ordre, memes types (empreinte f78ce90c..., inchangee).
-- Seule la CTE closing change.
--
-- Ancienne regle : cloture cherchee seulement si market_provider existe
--   (fournisseur du dernier snapshot capte dans les 6 h avant la prevision)
--   et captured_at > market_captured_at.
-- Nouvelle regle : dernier snapshot Pinnacle 1X2 complet tel que
--   predicted_at < captured_at < kickoff_at et captured_at >= kickoff_at - 15 min,
--   avec odds > 1 et exactement 3 lignes (home, draw, away).
-- La reference d'entree (entry_*, market_*) est inchangee.
--
-- Verification post-application (26 decembre 2026) : 308 lignes, 85 clotures
-- (20 avant), les 20 clotures d'origine identiques (empreinte 4a49fb8e...),
-- lecture de la vue en 0,49 s avec le role service_role.

CREATE OR REPLACE VIEW public.football_quality_samples_with_closing_v1 AS
WITH s AS MATERIALIZED (
  SELECT forecast_id, event_id, model_run_id, model_version, competition,
         home_team, away_team, kickoff_at, predicted_at, recorded_at,
         kickoff_at_snapshot, home_probability, draw_probability,
         away_probability, home_score, away_score, result_observed_at,
         actual_outcome, log_loss, brier_score, external_id, event_rank,
         version_rank, selection_policy, uniform_log_loss,
         uniform_brier_score, history_matches, historical_log_loss,
         historical_brier_score, market_provider, market_captured_at,
         market_log_loss, market_brier_score, forecast_rank, model_cohort
  FROM football_quality_samples_deduplicated_v1
), lk AS MATERIALIZED (
  SELECT event_id, odds_external_id
  FROM paper_event_identity_links_v1
), entry AS (
  SELECT s.*,
         lk.odds_external_id AS link_odds_event_id,
         e.home_odds AS entry_home_odds,
         e.draw_odds AS entry_draw_odds,
         e.away_odds AS entry_away_odds
  FROM s
  LEFT JOIN lk ON lk.event_id = s.event_id
  LEFT JOIN LATERAL (
    SELECT max(o.odds) FILTER (WHERE o.market = 'home') AS home_odds,
           max(o.odds) FILTER (WHERE o.market = 'draw') AS draw_odds,
           max(o.odds) FILTER (WHERE o.market = 'away') AS away_odds
    FROM live_odds o
    WHERE o.market = ANY (ARRAY['home','draw','away'])
      AND o.event_id = ANY (ARRAY[s.external_id, lk.odds_external_id])
      AND o.provider = s.market_provider
      AND o.captured_at = s.market_captured_at
    GROUP BY o.event_id
    HAVING count(DISTINCT o.market) = 3
    ORDER BY (o.event_id = s.external_id) DESC
    LIMIT 1
  ) e ON true
), closing AS (
  SELECT en.*,
         c.provider AS closing_provider,
         c.captured_at AS closing_captured_at,
         c.home_odds AS closing_home_odds,
         c.draw_odds AS closing_draw_odds,
         c.away_odds AS closing_away_odds
  FROM entry en
  LEFT JOIN LATERAL (
    SELECT o.provider,
           o.captured_at,
           max(o.odds) FILTER (WHERE o.market = 'home') AS home_odds,
           max(o.odds) FILTER (WHERE o.market = 'draw') AS draw_odds,
           max(o.odds) FILTER (WHERE o.market = 'away') AS away_odds
    FROM live_odds o
    WHERE o.market = ANY (ARRAY['home','draw','away'])
      AND o.event_id = ANY (ARRAY[en.external_id, en.link_odds_event_id])
      AND o.provider = 'pinnacle'
      AND o.odds > 1
      AND o.captured_at > en.predicted_at
      AND o.captured_at < en.kickoff_at
      AND o.captured_at >= en.kickoff_at - interval '15 minutes'
    GROUP BY o.event_id, o.provider, o.captured_at
    HAVING count(DISTINCT o.market) = 3 AND count(*) = 3
    ORDER BY o.captured_at DESC
    LIMIT 1
  ) c ON true
)
SELECT forecast_id, event_id, model_run_id, model_version, competition,
       home_team, away_team, kickoff_at, predicted_at, recorded_at,
       kickoff_at_snapshot, home_probability, draw_probability,
       away_probability, home_score, away_score, result_observed_at,
       actual_outcome, log_loss, brier_score, external_id, event_rank,
       version_rank, selection_policy, uniform_log_loss, uniform_brier_score,
       history_matches, historical_log_loss, historical_brier_score,
       market_provider, market_captured_at, market_log_loss,
       market_brier_score, forecast_rank, model_cohort,
       entry_home_odds, entry_draw_odds, entry_away_odds,
       closing_provider, closing_captured_at,
       closing_home_odds, closing_draw_odds, closing_away_odds,
  CASE WHEN closing_home_odds IS NOT NULL AND closing_draw_odds IS NOT NULL AND closing_away_odds IS NOT NULL
       THEN 1.0 / closing_home_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds)
       ELSE NULL::numeric END AS closing_home_probability,
  CASE WHEN closing_home_odds IS NOT NULL AND closing_draw_odds IS NOT NULL AND closing_away_odds IS NOT NULL
       THEN 1.0 / closing_draw_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds)
       ELSE NULL::numeric END AS closing_draw_probability,
  CASE WHEN closing_home_odds IS NOT NULL AND closing_draw_odds IS NOT NULL AND closing_away_odds IS NOT NULL
       THEN 1.0 / closing_away_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds)
       ELSE NULL::numeric END AS closing_away_probability,
  CASE WHEN closing_home_odds IS NOT NULL AND closing_draw_odds IS NOT NULL AND closing_away_odds IS NOT NULL AND actual_outcome IS NOT NULL
       THEN -ln(CASE actual_outcome
                  WHEN 'home' THEN 1.0 / closing_home_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds)
                  WHEN 'draw' THEN 1.0 / closing_draw_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds)
                  ELSE 1.0 / closing_away_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds)
                END)
       ELSE NULL::numeric END AS closing_log_loss,
  CASE WHEN closing_home_odds IS NOT NULL AND closing_draw_odds IS NOT NULL AND closing_away_odds IS NOT NULL AND actual_outcome IS NOT NULL
       THEN power(1.0 / closing_home_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds) - (CASE WHEN actual_outcome = 'home' THEN 1 ELSE 0 END)::numeric, 2::numeric)
          + power(1.0 / closing_draw_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds) - (CASE WHEN actual_outcome = 'draw' THEN 1 ELSE 0 END)::numeric, 2::numeric)
          + power(1.0 / closing_away_odds / (1.0 / closing_home_odds + 1.0 / closing_draw_odds + 1.0 / closing_away_odds) - (CASE WHEN actual_outcome = 'away' THEN 1 ELSE 0 END)::numeric, 2::numeric)
       ELSE NULL::numeric END AS closing_brier_score
FROM closing;

-- Retour arriere : re-appliquer la definition precedente de la vue, ou la
-- CTE closing utilisait o.provider = en.market_provider et
-- o.captured_at > en.market_captured_at AND o.captured_at < en.kickoff_at,
-- sans borne de 15 minutes ni garde odds > 1 / count(*) = 3.

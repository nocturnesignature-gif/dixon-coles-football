-- Cohort progress toward the 300-match validation threshold.
-- Cohort = scored, deduplicated quality samples from -home-advantage-fix-v1 runs.
-- Source: football_quality_samples_deduplicated_v1 (already scored + deduplicated).
-- Read-only: no table is modified.

-- 1. Weekly cohort progression.
select
  date_trunc('week', kickoff_at)::date as week_start,
  count(distinct event_id) as scored_matches,
  round(avg(log_loss)::numeric, 4) as mean_log_loss,
  round(avg(brier_score)::numeric, 4) as mean_brier
from football_quality_samples_deduplicated_v1
where model_version like '%-home-advantage-fix-v1'
group by 1
order by 1;

-- 2. Distance to the 300-match threshold.
with cohort as (
  select distinct event_id
  from football_quality_samples_deduplicated_v1
  where model_version like '%-home-advantage-fix-v1'
)
select
  (select count(*) from cohort) as scored_matches,
  greatest(0, 300 - (select count(*) from cohort)) as remaining_to_300,
  round(100.0 * (select count(*) from cohort) / 300, 1) as pct_of_threshold;

-- 3. Per-league cohort breakdown.
select
  competition,
  count(distinct event_id) as scored_matches,
  round(avg(log_loss)::numeric, 4) as mean_log_loss,
  round(avg(brier_score)::numeric, 4) as mean_brier
from football_quality_samples_deduplicated_v1
where model_version like '%-home-advantage-fix-v1'
group by 1
order by scored_matches desc;

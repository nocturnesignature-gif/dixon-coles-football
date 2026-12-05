-- Cohort progress toward the 300-match validation threshold.
-- Cohort = forecasts produced by the -home-advantage-fix-v1 runs only.
-- Read-only: no table is modified.

-- 1. Weekly cohort progression: issued, played, scored.
select
  date_trunc('week', f.kickoff_at_snapshot)::date as week_start,
  count(distinct f.event_id) as cohort_matches,
  count(distinct f.event_id) filter (where f.kickoff_at_snapshot < now()) as played,
  count(distinct f.event_id) filter (where s.completed) as scored
from football_forecasts_v4 f
join football_model_runs_v4 r on r.id = f.model_run_id
join football_events_v4 e on e.id = f.event_id
left join football_score_observations_v4 s on s.external_id = e.external_id
where r.model_version like '%-home-advantage-fix-v1'
group by 1
order by 1;

-- 2. Distance to the 300-match threshold.
with cohort as (
  select distinct f.event_id
  from football_forecasts_v4 f
  join football_model_runs_v4 r on r.id = f.model_run_id
  where r.model_version like '%-home-advantage-fix-v1'
),
scored as (
  select c.event_id
  from cohort c
  join football_events_v4 e on e.id = c.event_id
  join football_score_observations_v4 s on s.external_id = e.external_id
  where s.completed
)
select
  (select count(*) from cohort) as cohort_total,
  (select count(*) from scored) as scored,
  greatest(0, 300 - (select count(*) from scored)) as remaining_to_300,
  round(100.0 * (select count(*) from scored) / 300, 1) as pct_of_threshold;

-- 3. Per-league cohort breakdown.
select
  e.competition,
  count(distinct f.event_id) as cohort_matches,
  count(distinct f.event_id) filter (where f.kickoff_at_snapshot < now()) as played,
  count(distinct f.event_id) filter (where s.completed) as scored
from football_forecasts_v4 f
join football_model_runs_v4 r on r.id = f.model_run_id
join football_events_v4 e on e.id = f.event_id
left join football_score_observations_v4 s on s.external_id = e.external_id
where r.model_version like '%-home-advantage-fix-v1'
group by 1
order by cohort_matches desc;

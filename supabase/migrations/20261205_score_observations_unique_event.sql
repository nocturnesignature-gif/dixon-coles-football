-- Unique key required for upserting scores by source + external_id.
-- Existing rows are already unique per event (145 rows, 145 distinct ids),
-- so this index builds without conflicts or deduplication.
create unique index if not exists football_score_observations_source_event_uniq
  on public.football_score_observations_v4 (source, external_id);

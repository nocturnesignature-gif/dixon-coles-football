"""Backfill finished scores for football-data.org events older than the 3-day window.

Uses one request per competition (11 total) instead of one per match, staying
well under the football-data.org free-tier rate limit. Upserts into
football_score_observations_v4 on (source, external_id).

Usage:
    python scripts/backfill_scores.py --days 60 --dry-run
    python scripts/backfill_scores.py --days 60
"""
import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

COMPETITION_CODES = {
    'Premier League': 'PL',
    'Championship': 'ELC',
    'Primera Division': 'PD',
    'Bundesliga': 'BL1',
    'Serie A': 'SA',
    'Ligue 1': 'FL1',
    'Eredivisie': 'DED',
    'Primeira Liga': 'PPL',
    'Campeonato Brasileiro Série A': 'BSA',
    'UEFA Champions League': 'CL',
    'Copa Libertadores': 'CLI',
}
SOURCE = 'football_data_org'


def supabase(path, method='GET', payload=None):
    base = os.environ.get('SUPABASE_URL', '').rstrip('/')
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '')
    if not base or not key:
        raise RuntimeError('missing_supabase_config')
    headers = {
        'apikey': key,
        'Authorization': f'Bearer {key}',
        'Content-Type': 'application/json',
        'Prefer': 'resolution=merge-duplicates,return=minimal',
    }
    req = urllib.request.Request(
        f'{base}/rest/v1/{path}',
        method=method,
        headers=headers,
        data=json.dumps(payload).encode() if payload is not None else None,
    )
    with urllib.request.urlopen(req, timeout=60) as response:
        body = response.read()
        return json.loads(body) if body else []


def missing_events(days):
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    path = (
        'football_events_v4?select=id,external_id,competition,home_team,away_team,kickoff_at'
        f'&source=eq.{SOURCE}&kickoff_at=gte.{since}&kickoff_at=lt.{datetime.now(timezone.utc).isoformat()}'
        '&order=kickoff_at.asc&limit=1000'
    )
    events = supabase(path)
    scored = supabase('football_score_observations_v4?select=external_id&completed=is.true&source=eq.' + SOURCE)
    have = {row['external_id'] for row in scored}
    return [e for e in events if e['external_id'] not in have]


def competition_matches(code, date_from, date_to, api_key):
    params = urllib.parse.urlencode({'dateFrom': date_from, 'dateTo': date_to, 'status': 'FINISHED'})
    req = urllib.request.Request(
        f'https://api.football-data.org/v4/competitions/{code}/matches?{params}',
        headers={'X-Auth-Token': api_key},
    )
    with urllib.request.urlopen(req, timeout=45) as response:
        return json.load(response).get('matches', [])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=60)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    api_key = os.environ.get('FOOTBALL_DATA_API_KEY', '')
    if not api_key:
        raise SystemExit('missing_football_data_api_key')

    events = missing_events(args.days)
    by_competition = {}
    for event in events:
        code = COMPETITION_CODES.get(event['competition'])
        if not code:
            continue
        by_competition.setdefault(code, []).append(event)

    date_from = (datetime.now(timezone.utc) - timedelta(days=args.days)).strftime('%Y-%m-%d')
    date_to = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    fetched_at = datetime.now(timezone.utc).isoformat()

    rows, per_competition, unmatched = [], {}, 0
    for code, competition_events in sorted(by_competition.items()):
        wanted = {e['external_id']: e for e in competition_events}
        matches = competition_matches(code, date_from, date_to, api_key)
        found = 0
        for match in matches:
            external_id = str(match.get('id'))
            event = wanted.get(external_id)
            if not event:
                continue
            full_time = (match.get('score') or {}).get('fullTime') or {}
            home_score, away_score = full_time.get('home'), full_time.get('away')
            if home_score is None or away_score is None:
                unmatched += 1
                continue
            rows.append({
                'source': SOURCE,
                'sport_key': code,
                'external_id': external_id,
                'fetched_at': fetched_at,
                'provider_updated_at': match.get('lastUpdated'),
                'kickoff_at': match.get('utcDate'),
                'home_team': event['home_team'],
                'away_team': event['away_team'],
                'completed': True,
                'home_score': int(home_score),
                'away_score': int(away_score),
                'payload': match,
            })
            found += 1
        per_competition[code] = {'missing': len(competition_events), 'resolved': found}

    print(json.dumps({'mode': 'backfill', 'dry_run': args.dry_run, 'missing_events': len(events), 'rows': len(rows), 'unmatched_scores': unmatched, 'per_competition': per_competition}, ensure_ascii=False, indent=2))
    if args.dry_run or not rows:
        return
    saved = 0
    for start in range(0, len(rows), 100):
        batch = rows[start:start + 100]
        supabase('football_score_observations_v4?on_conflict=source,external_id', method='POST', payload=batch)
        saved += len(batch)
    print(f'upserted {saved} score rows')


if __name__ == '__main__':
    main()

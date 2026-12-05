"""Link live_odds events to football_events_v4 fixtures.

Bridges the two identifier spaces:
  live_odds.event_id             -> 32-char hash
  football_events_v4.external_id -> numeric provider id

Dry-run by default: prints proposed links, ambiguity counts and unmatched
events without writing anything. Pass --apply to insert verified links into
odds_event_links (idempotent on (source, odds_event_id)).

Nothing here touches bankrolls, calibration flags or paper trading.

Run: python scripts/link_odds_events.py
     python scripts/link_odds_events.py --apply
"""

import argparse
import json
import os
import re
import unicodedata
import urllib.request
from collections import defaultdict

SUFFIXES = {
    "fc", "afc", "cf", "rc", "ssc", "us", "sc", "ac", "as", "sv", "cd",
    "ud", "ca", "club", "de", "futbol", "calcio",
}

ALIASES = {
    "brighton and hove albion": "brighton",
    "brighton & hove albion": "brighton",
    "brighton": "brighton",
    "manchester city": "manchester city",
    "manchester united": "manchester united",
    "man utd": "manchester united",
    "newcastle united": "newcastle",
    "newcastle": "newcastle",
    "tottenham hotspur": "tottenham",
    "tottenham": "tottenham",
    "wolverhampton wanderers": "wolves",
    "wolverhampton": "wolves",
    "wolves": "wolves",
    "nottingham forest": "nottingham forest",
    "nottm forest": "nottingham forest",
    "west ham united": "west ham",
    "west ham": "west ham",
    "leicester city": "leicester",
    "leeds united": "leeds",
    "ipswich town": "ipswich",
    "hull city": "hull",
    "coventry city": "coventry",
    "celta vigo": "celta vigo",
    "rc celta de vigo": "celta vigo",
    "real betis": "betis",
    "real sociedad": "sociedad",
    "athletic bilbao": "athletic bilbao",
    "athletic club": "athletic bilbao",
    "fc barcelona": "barcelona",
    "barcelona": "barcelona",
    "atletico madrid": "atletico madrid",
    "atletico de madrid": "atletico madrid",
    "bayern munich": "bayern munich",
    "bayern muenchen": "bayern munich",
    "borussia dortmund": "dortmund",
    "dortmund": "dortmund",
    "borussia moenchengladbach": "gladbach",
    "paris saint germain": "psg",
    "paris sg": "psg",
    "psg": "psg",
    "olympique marseille": "marseille",
    "olympique de marseille": "marseille",
    "internazionale": "inter",
    "inter milan": "inter",
    "ac milan": "milan",
    "milan": "milan",
    "ssc napoli": "napoli",
    "napoli": "napoli",
    "as roma": "roma",
    "roma": "roma",
    "ss lazio": "lazio",
    "lazio": "lazio",
}


def strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize(name: str) -> str:
    text = strip_accents(name or "").lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    tokens = [t for t in text.split() if t and t not in SUFFIXES]
    cleaned = " ".join(tokens)
    if cleaned in ALIASES:
        return ALIASES[cleaned]
    for alias, target in ALIASES.items():
        if cleaned.startswith(alias + " ") or cleaned.endswith(" " + alias):
            return target
    return cleaned


def supabase_config():
    base = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base or not key:
        raise SystemExit("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
    return base, key


def request_json(base, key, path, method="GET", payload=None):
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(f"{base}/rest/v1/{path}", method=method, headers=headers, data=body)
    with urllib.request.urlopen(req, timeout=30) as response:
        raw = response.read().decode()
        return json.loads(raw) if raw else []


def fetch_odds_events(base, key):
    query = "live_odds?select=event_id,home_team,away_team&order=captured_at.desc"
    rows = request_json(base, key, query)
    seen = {}
    for row in rows:
        seen.setdefault(row["event_id"], row)
    return list(seen.values())


def fetch_existing_links(base, key):
    rows = request_json(base, key, "odds_event_links?select=source,odds_event_id")
    return {r["odds_event_id"] for r in rows if r.get("source") == "live_odds"}


def fetch_fixtures(base, key):
    query = (
        "football_events_v4?select=external_id,home_team,away_team,kickoff_at,sport_key"
        "&external_id=not.is.null&order=kickoff_at.desc&limit=2000"
    )
    return request_json(base, key, query)


def build_index(fixtures):
    index = defaultdict(list)
    for fixture in fixtures:
        key = (normalize(fixture["home_team"]), normalize(fixture["away_team"]))
        index[key].append(fixture)
    return index


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="write verified links to odds_event_links")
    args = parser.parse_args()

    base, key = supabase_config()
    odds_events = fetch_odds_events(base, key)
    linked = fetch_existing_links(base, key)
    fixtures = fetch_fixtures(base, key)
    index = build_index(fixtures)

    orphans = [e for e in odds_events if e["event_id"] not in linked]
    verified, ambiguous, unmatched = [], [], []

    for event in orphans:
        pair = (normalize(event["home_team"]), normalize(event["away_team"]))
        candidates = index.get(pair, [])
        if len(candidates) == 1:
            verified.append((event, candidates[0]))
        elif len(candidates) > 1:
            ambiguous.append((event, candidates))
        else:
            unmatched.append(event)

    print(f"live_odds distinct events: {len(odds_events)}")
    print(f"already linked: {len(linked)}")
    print(f"orphans evaluated: {len(orphans)}")
    print(f"verified candidates: {len(verified)}")
    print(f"ambiguous (needs review): {len(ambiguous)}")
    print(f"unmatched: {len(unmatched)}")

    for event, fixture in verified:
        print(f"  LINK  {event['event_id']}  {event['home_team']} - {event['away_team']}"
              f"  -> {fixture['external_id']}")

    for event, candidates in ambiguous:
        ids = ", ".join(c["external_id"] for c in candidates)
        print(f"  AMBIG {event['event_id']}  {event['home_team']} - {event['away_team']}  -> {ids}")

    for event in unmatched:
        print(f"  NONE  {event['event_id']}  {event['home_team']} - {event['away_team']}")

    if not args.apply:
        print("\ndry-run only: no rows written. Re-run with --apply to insert verified links.")
        return

    payload = [
        {
            "source": "live_odds",
            "odds_event_id": event["event_id"],
            "football_external_id": fixture["external_id"],
            "verified": True,
            "notes": f"auto: {event['home_team']} - {event['away_team']}",
        }
        for event, fixture in verified
    ]
    for start in range(0, len(payload), 100):
        request_json(base, key, "odds_event_links?on_conflict=source,odds_event_id", "POST", payload[start:start + 100])
    print(f"\ninserted/updated {len(payload)} verified links")


if __name__ == "__main__":
    main()

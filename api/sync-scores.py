"""Ingest completed match scores into football_score_observations_v4.

Pulls the last few days of finished fixtures from The Odds API scores endpoint
and upserts one row per (source, external_id). Requires the unique index in
supabase/migrations/20261205_score_observations_unique_event.sql.

Usage: GET /api/sync-scores
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from flask import Flask, jsonify

app = Flask(__name__)
SPORT_KEYS = {
    "Premier League": "soccer_epl",
    "Primera Division": "soccer_spain_la_liga",
    "La Liga - Spain": "soccer_spain_la_liga",
    "Bundesliga": "soccer_germany_bundesliga",
    "Bundesliga - Germany": "soccer_germany_bundesliga",
    "Serie A": "soccer_italy_serie_a",
    "Ligue 1": "soccer_france_ligue_one",
    "Ligue 1 - France": "soccer_france_ligue_one",
}
DAYS_FROM = 3


def request_json(path, method="GET", payload=None):
    base = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base or not key:
        raise RuntimeError("missing_supabase_config")
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    req = urllib.request.Request(
        f"{base}/rest/v1/{path}",
        method=method,
        headers=headers,
        data=json.dumps(payload).encode() if payload is not None else None,
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response) if response.length else []


def score_for(scores, team):
    for entry in scores or []:
        if entry.get("name") == team:
            return int(entry["score"])
    return None


@app.get("/api/sync-scores")
def sync_scores():
    api_key = os.environ.get("THE_ODDS_API_KEY", "")
    if not api_key:
        return jsonify({"ok": False, "error": "missing_the_odds_api_key"}), 500
    try:
        fetched_at = datetime.now(timezone.utc).isoformat()
        rows, per_league, skipped = [], {}, 0
        for sport_key in sorted(set(SPORT_KEYS.values())):
            params = urllib.parse.urlencode({"apiKey": api_key, "daysFrom": DAYS_FROM})
            try:
                with urllib.request.urlopen(
                    f"https://api.the-odds-api.com/v4/sports/{sport_key}/scores/?{params}", timeout=25
                ) as response:
                    events = json.load(response)
            except urllib.error.HTTPError as exc:
                return jsonify({
                    "ok": False,
                    "error": f"scores_api_http_{exc.code}",
                    "sport_key": sport_key,
                    "details": exc.read().decode(errors="replace")[:300],
                }), 502
            completed = 0
            for event in events:
                if not event.get("completed"):
                    continue
                home_score = score_for(event.get("scores"), event.get("home_team"))
                away_score = score_for(event.get("scores"), event.get("away_team"))
                if home_score is None or away_score is None:
                    skipped += 1
                    continue
                rows.append({
                    "source": "the_odds_api",
                    "sport_key": sport_key,
                    "external_id": event["id"],
                    "fetched_at": fetched_at,
                    "provider_updated_at": event.get("last_update"),
                    "kickoff_at": event.get("commence_time"),
                    "home_team": event.get("home_team"),
                    "away_team": event.get("away_team"),
                    "completed": True,
                    "home_score": home_score,
                    "away_score": away_score,
                    "payload": event,
                })
                completed += 1
            per_league[sport_key] = completed
        saved = 0
        for start in range(0, len(rows), 100):
            batch = rows[start:start + 100]
            request_json("football_score_observations_v4?on_conflict=source,external_id", method="POST", payload=batch)
            saved += len(batch)
        return jsonify({
            "ok": True,
            "fetched_at": fetched_at,
            "completed_by_league": per_league,
            "rows_upserted": saved,
            "skipped_missing_scores": skipped,
        })
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return jsonify({"ok": False, "error": "score_sync_failed", "details": str(exc)}), 500


if __name__ == "__main__":
    app.run()

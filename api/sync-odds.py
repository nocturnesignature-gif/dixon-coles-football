"""Capture prospective opening odds into live_odds and historical_match_odds."""
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from flask import Flask, jsonify, request

app = Flask(__name__)
SPORT_KEYS = {
    "Premier League": "soccer_epl",
    "EPL": "soccer_epl",
    "Championship": "soccer_efl_champ",
    "Primera Division": "soccer_spain_la_liga",
    "La Liga - Spain": "soccer_spain_la_liga",
    "Bundesliga": "soccer_germany_bundesliga",
    "Bundesliga - Germany": "soccer_germany_bundesliga",
    "Serie A": "soccer_italy_serie_a",
    "Ligue 1": "soccer_france_ligue_one",
    "Ligue 1 - France": "soccer_france_ligue_one",
    "Primeira Liga": "soccer_portugal_primeira_liga",
    "Eredivisie": "soccer_netherlands_eredivisie",
    "UEFA Champions League": "soccer_uefa_champs_league",
}
STOP = {"fc", "cf", "ac", "sc", "as", "ss", "calcio", "1901", "de", "du", "des", "the"}


def request_json(path, method="GET", payload=None, extra_headers=None):
    base = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base or not key:
        raise RuntimeError("missing_supabase_config")
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "application/json", "Prefer": "resolution=ignore-duplicates,return=representation"}
    headers.update(extra_headers or {})
    req = urllib.request.Request(f"{base}/rest/v1/{path}", method=method, headers=headers, data=json.dumps(payload).encode() if payload is not None else None)
    with urllib.request.urlopen(req, timeout=30) as response:
        raw = response.read().decode()
        return json.loads(raw) if raw else []


def normalize(name):
    text = unicodedata.normalize("NFD", name or "")
    tokens = re.split(r"[^a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c)).lower())
    return {t for t in tokens if t and t not in STOP}


def same_match(event, odds_event):
    home, away = normalize(event["home_team"]), normalize(event["away_team"])
    odds_home, odds_away = normalize(odds_event["home_team"]), normalize(odds_event["away_team"])
    home_score = len(home & odds_home) / max(1, len(home | odds_home))
    away_score = len(away & odds_away) / max(1, len(away | odds_away))
    kickoff = datetime.fromisoformat(event["kickoff_at"].replace("Z", "+00:00"))
    odds_kickoff = datetime.fromisoformat(odds_event["commence_time"].replace("Z", "+00:00"))
    return home_score >= 0.5 and away_score >= 0.5 and abs((kickoff - odds_kickoff).total_seconds()) <= 7200


def upsert_odds_fixture(event, odds_event, sport_key):
    """Mirror a matched The Odds event into football_events_v4.

    Identity comes from the odds provider event id, while kickoff and club ids
    are taken from the matched football_data_org fixture so that
    paper_event_identity_links_v1 can join the two sources on strictly equal
    kickoff_at and club ids.
    """
    row = {
        "source": "the_odds_api",
        "external_id": odds_event["id"],
        "sport_key": sport_key,
        "competition": event["competition"],
        "home_team": odds_event["home_team"],
        "away_team": odds_event["away_team"],
        "home_club_id": event.get("home_club_id"),
        "away_club_id": event.get("away_club_id"),
        "kickoff_at": event["kickoff_at"],
        "kickoff_source_verified": True,
        "status": "scheduled",
        "active": True,
    }
    request_json(
        "football_events_v4?on_conflict=source,external_id",
        method="POST",
        payload=[row],
        extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
    )


@app.get("/api/sync-odds")
def sync_odds():
    api_key = os.environ.get("THE_ODDS_API_KEY", "")
    if not api_key:
        return jsonify({"ok": False, "error": "missing_the_odds_api_key"}), 500
    try:
        now = datetime.now(timezone.utc)
        events = request_json("football_events_v4?select=id,external_id,source,active,competition,home_team,away_team,home_club_id,away_club_id,kickoff_at&order=kickoff_at.asc&limit=1000")
        events = [e for e in events if e.get("source") == "football_data_org" and e.get("active") and e.get("kickoff_at") and now < datetime.fromisoformat(e["kickoff_at"].replace("Z", "+00:00")) < now + timedelta(days=14)]
        saved_live = saved_history = matched = fixtures_saved = 0
        requested = set()
        for event in events:
            sport_key = SPORT_KEYS.get(event["competition"])
            if not sport_key or sport_key in requested:
                continue
            requested.add(sport_key)
            params = urllib.parse.urlencode({"apiKey": api_key, "regions": "eu", "markets": "h2h", "oddsFormat": "decimal"})
            try:
                with urllib.request.urlopen(f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds?{params}", timeout=25) as response:
                    odds_events = json.load(response)
            except urllib.error.HTTPError as exc:
                return jsonify({"ok": False, "error": f"odds_api_http_{exc.code}", "sport_key": sport_key, "details": exc.read().decode(errors="replace")[:300]}), 502
            for odds_event in odds_events:
                if not same_match(event, odds_event):
                    continue
                matched += 1
                try:
                    upsert_odds_fixture(event, odds_event, sport_key)
                    fixtures_saved += 1
                except (urllib.error.URLError, TimeoutError, ValueError):
                    pass
                bookmaker = next(iter(odds_event.get("bookmakers", [])), None)
                market = next((m for m in bookmaker.get("markets", []) if m.get("key") == "h2h"), None) if bookmaker else None
                if not market:
                    continue
                prices = {o["name"]: o["price"] for o in market.get("outcomes", [])}
                captured_at = datetime.now(timezone.utc).isoformat()
                kickoff = event["kickoff_at"]
                live_rows, history_rows = [], []
                for market_name, outcome_name in (("home", odds_event["home_team"]), ("draw", "Draw"), ("away", odds_event["away_team"])):
                    price = prices.get(outcome_name)
                    if not price:
                        continue
                    live_rows.append({"event_id": event["external_id"], "home_team": event["home_team"], "away_team": event["away_team"], "market": market_name, "odds": price, "provider": bookmaker.get("key", "the_odds_api"), "captured_at": captured_at})
                    history_rows.append({"match_date": kickoff[:10], "league": event["competition"], "home_team": event["home_team"], "away_team": event["away_team"], "market": market_name, "bookmaker": bookmaker.get("key", "the_odds_api"), "odds_type": "prediction", "odds": price, "captured_at": captured_at, "source": "the_odds_api", "event_id": event["external_id"], "kickoff_at": kickoff})
                if live_rows:
                    request_json("live_odds", method="POST", payload=live_rows)
                    saved_live += len(live_rows)
                if history_rows:
                    request_json("historical_match_odds?on_conflict=match_date,league,home_team,away_team,market,bookmaker,odds_type", method="POST", payload=history_rows)
                    saved_history += len(history_rows)
        return jsonify({"ok": True, "events_processed": len(events), "events_matched": matched, "odds_fixtures_saved": fixtures_saved, "live_odds_saved": saved_live, "historical_prediction_rows_saved": saved_history})
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return jsonify({"ok": False, "error": "odds_sync_failed", "details": str(exc)}), 500


if __name__ == "__main__":
    app.run()

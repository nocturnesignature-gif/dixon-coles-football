"""Capture prospective opening odds into live_odds and historical_match_odds."""
import hmac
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
SAMPLE_LIMIT = 10
NEAR_MISS_MINUTES = 120
DISPLAY_BOOKMAKERS = ("winamax_fr",)
UPCOMING_DAYS = 14
PAGE_SIZE = 500

# Provider short labels -> football_data_org wording. Applied to the lowercased,
# accent-stripped name before tokenisation so multi-word abbreviations collapse.
TEAM_ALIASES = {
    "olympique lyonnais": "lyon",
    "olympique de lyon": "lyon",
    "cf estrela da amadora": "estrela",
    "estrela da amadora": "estrela",
    "cf estrela": "estrela",
    "fc internazionale milano": "inter milan",
    "internazionale milano": "inter milan",
    "internazionale": "inter",
    "fc bayern munchen": "bayern munich",
    "bayern munchen": "bayern munich",
    "paris saint germain": "psg",
    "paris sg": "psg",
    "real betis balompie": "betis",
    "real sociedad de futbol": "real sociedad",
    "club atletico de madrid": "atletico madrid",
    "atletico de madrid": "atletico madrid",
    "athletic club": "athletic bilbao",
    "sporting clube de portugal": "sporting cp",
    "sporting lisbon": "sporting cp",
    "feyenoord rotterdam": "feyenoord",
    "psv eindhoven": "psv",
    "bb ergo": "psv",
    "sv 07 elversberg": "elversberg",
    "rcd espanyol de barcelona": "espanyol",
    "rc celta de vigo": "celta vigo",
    "twente '65": "twente enschede",
    "angers sco": "angers",
    "rc strasbourg alsace": "strasbourg",
    "stade brestois 29": "brest",
    "racing club de lens": "rc lens",
    "stade rennais fc 1901": "rennes",
}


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


def read_upcoming_fixtures(now):
    """Read active football_data_org fixtures kicking off within the horizon.

    Filtering happens in the database and every page is followed, so the result
    does not depend on how many past events the table holds. A plain
    order=kickoff_at.asc&limit=1000 read returns only past events once the table
    holds 1000 of them.
    """
    select = "id,external_id,source,active,competition,home_team,away_team,home_club_id,away_club_id,kickoff_at"
    horizon = now + timedelta(days=UPCOMING_DAYS)
    rows, offset = [], 0
    while True:
        query = urllib.parse.urlencode([
            ("select", select),
            ("source", "eq.football_data_org"),
            ("active", "eq.true"),
            ("kickoff_at", "gt." + now.isoformat()),
            ("kickoff_at", "lt." + horizon.isoformat()),
            ("order", "kickoff_at.asc,id.asc"),
            ("offset", str(offset)),
            ("limit", str(PAGE_SIZE)),
        ])
        page = request_json("football_events_v4?" + query)
        rows.extend(page)
        if len(page) < PAGE_SIZE:
            return rows
        offset += len(page)


def normalize(name):
    text = unicodedata.normalize("NFD", name or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    for alias, target in TEAM_ALIASES.items():
        if alias in text:
            text = text.replace(alias, target)
    return {t for t in re.split(r"[^a-z0-9]+", text) if t and t not in STOP}


def match_metrics(event, odds_event):
    """Score a candidate pair so failures can be explained afterwards."""
    home, away = normalize(event["home_team"]), normalize(event["away_team"])
    odds_home, odds_away = normalize(odds_event["home_team"]), normalize(odds_event["away_team"])
    home_score = len(home & odds_home) / max(1, len(home | odds_home))
    away_score = len(away & odds_away) / max(1, len(away | odds_away))
    kickoff = datetime.fromisoformat(event["kickoff_at"].replace("Z", "+00:00"))
    odds_kickoff = datetime.fromisoformat(odds_event["commence_time"].replace("Z", "+00:00"))
    delta_minutes = int(abs((kickoff - odds_kickoff).total_seconds()) // 60)
    return {
        "home_score": round(home_score, 3),
        "away_score": round(away_score, 3),
        "delta_minutes": delta_minutes,
        "matched": home_score >= 0.5 and away_score >= 0.5 and delta_minutes <= 120,
    }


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


def save_display_odds(odds_event, bookmakers):
    """Store the latest prices of display-only bookmakers.

    These rows go to display_odds_v1, never to live_odds, so validation, CLV
    and quality views cannot see them. A failure here must not affect the
    main odds capture.
    """
    captured_at = datetime.now(timezone.utc).isoformat()
    rows = []
    for key in DISPLAY_BOOKMAKERS:
        bookmaker = next((b for b in bookmakers if b.get("key") == key), None)
        market = next((m for m in bookmaker.get("markets", []) if m.get("key") == "h2h"), None) if bookmaker else None
        if not market:
            continue
        prices = {o["name"]: o["price"] for o in market.get("outcomes", [])}
        for market_name, outcome_name in (("home", odds_event["home_team"]), ("draw", "Draw"), ("away", odds_event["away_team"])):
            price = prices.get(outcome_name)
            if price and float(price) > 1:
                rows.append({"odds_event_id": odds_event["id"], "bookmaker": key, "market": market_name, "odds": price, "captured_at": captured_at})
    if not rows:
        return 0
    try:
        request_json(
            "display_odds_v1?on_conflict=odds_event_id,bookmaker,market",
            method="POST",
            payload=rows,
            extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
        )
    except (urllib.error.URLError, TimeoutError, ValueError):
        return 0
    return len(rows)


def record_miss(samples, event, odds_event, metrics, reason):
    """Keep a bounded sample of near misses; exact misses are far too many."""
    if len(samples) >= SAMPLE_LIMIT:
        return
    samples.append({
        "reason": reason,
        "fixture": event["home_team"] + " - " + event["away_team"],
        "odds_event": odds_event["home_team"] + " - " + odds_event["away_team"],
        "home_score": metrics["home_score"],
        "away_score": metrics["away_score"],
        "delta_minutes": metrics["delta_minutes"],
    })


def find_best_fixture(sport_events, claimed, odds_event):
    """Return (event, metrics) for the best matching fixture, else a near miss."""
    best = None
    near = None
    for event in sport_events:
        if event["id"] in claimed:
            continue
        metrics = match_metrics(event, odds_event)
        if metrics["matched"]:
            rank = (metrics["home_score"] + metrics["away_score"], -metrics["delta_minutes"])
            if best is None or rank > best[0]:
                best = (rank, event, metrics)
            continue
        same_kickoff = metrics["delta_minutes"] <= NEAR_MISS_MINUTES
        names_match = metrics["home_score"] >= 0.5 and metrics["away_score"] >= 0.5
        partial_names = metrics["home_score"] >= 0.5 or metrics["away_score"] >= 0.5
        reason = None
        if names_match and not same_kickoff:
            reason = "kickoff_delta"
        elif same_kickoff and partial_names and not names_match:
            reason = "name_mismatch"
        if reason and near is None:
            near = (event, metrics, reason)
    if best is not None:
        return best[1], best[2], None
    return None, None, near


def caller_auth_status():
    """Classify the caller without rejecting anything (log-only mode).

    Secrets are only compared, never logged or returned.
    """
    sync_secret = os.environ.get("SYNC_SECRET", "")
    cron_secret = os.environ.get("CRON_SECRET", "")
    supplied = request.headers.get("x-sync-secret", "")
    bearer = request.headers.get("Authorization", "")
    bearer = bearer[7:] if bearer.startswith("Bearer ") else ""
    if sync_secret and supplied and hmac.compare_digest(supplied.encode(), sync_secret.encode()):
        return "sync_secret_valid"
    if cron_secret and bearer and hmac.compare_digest(bearer.encode(), cron_secret.encode()):
        return "cron_secret_valid"
    if supplied or bearer:
        return "credential_invalid"
    return "unsigned"


def log_caller():
    try:
        app.logger.warning(
            "sync-odds caller auth=%s user_agent=%s",
            caller_auth_status(),
            request.headers.get("User-Agent", "")[:80],
        )
    except Exception:
        app.logger.warning("sync-odds caller classification failed")


@app.get("/api/sync-odds")
def sync_odds():
    log_caller()
    api_key = os.environ.get("THE_ODDS_API_KEY", "")
    if not api_key:
        return jsonify({"ok": False, "error": "missing_the_odds_api_key"}), 500
    try:
        now = datetime.now(timezone.utc)
        events = read_upcoming_fixtures(now)
        if not events:
            # A silent success here hid the loss of all odds capture. Fail loudly.
            return jsonify({"ok": False, "error": "no_upcoming_fixtures", "events_processed": 0}), 502
        saved_live = saved_history = matched = fixtures_saved = near_misses = 0
        display_saved = 0
        unmatched_samples = []
        by_sport = {}
        for event in events:
            sport_key = SPORT_KEYS.get(event["competition"])
            if sport_key:
                by_sport.setdefault(sport_key, []).append(event)
        for sport_key, sport_events in by_sport.items():
            params = urllib.parse.urlencode({"apiKey": api_key, "regions": "eu", "markets": "h2h", "oddsFormat": "decimal"})
            try:
                with urllib.request.urlopen(f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds?{params}", timeout=25) as response:
                    odds_events = json.load(response)
            except urllib.error.HTTPError as exc:
                return jsonify({"ok": False, "error": f"odds_api_http_{exc.code}", "sport_key": sport_key, "details": exc.read().decode(errors="replace")[:300]}), 502
            claimed = set()
            for odds_event in odds_events:
                event, metrics, near = find_best_fixture(sport_events, claimed, odds_event)
                if event is None:
                    if near:
                        near_misses += 1
                        record_miss(unmatched_samples, near[0], odds_event, near[1], near[2])
                    continue
                claimed.add(event["id"])
                matched += 1
                try:
                    upsert_odds_fixture(event, odds_event, sport_key)
                    fixtures_saved += 1
                except (urllib.error.URLError, TimeoutError, ValueError):
                    pass
                bookmakers = odds_event.get("bookmakers", [])
                display_saved += save_display_odds(odds_event, bookmakers)
                bookmaker = next((b for b in bookmakers if b.get("key") == "pinnacle"), None)
                if bookmaker is None:
                    bookmaker = bookmakers[0] if bookmakers else None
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
                    live_rows.append({"event_id": odds_event["id"], "home_team": odds_event["home_team"], "away_team": odds_event["away_team"], "market": market_name, "odds": price, "provider": bookmaker.get("key", "the_odds_api"), "captured_at": captured_at})
                    history_rows.append({"match_date": kickoff[:10], "league": event["competition"], "home_team": event["home_team"], "away_team": event["away_team"], "market": market_name, "bookmaker": bookmaker.get("key", "the_odds_api"), "odds_type": "prediction", "odds": price, "captured_at": captured_at, "source": "the_odds_api", "event_id": event["external_id"], "kickoff_at": kickoff})
                if live_rows:
                    request_json("live_odds", method="POST", payload=live_rows)
                    saved_live += len(live_rows)
                if history_rows:
                    request_json("historical_match_odds?on_conflict=match_date,league,home_team,away_team,market,bookmaker,odds_type", method="POST", payload=history_rows)
                    saved_history += len(history_rows)
        return jsonify({"ok": True, "events_processed": len(events), "sports_requested": len(by_sport), "events_matched": matched, "odds_fixtures_saved": fixtures_saved, "live_odds_saved": saved_live, "historical_prediction_rows_saved": saved_history, "display_odds_saved": display_saved, "near_misses": near_misses, "near_miss_samples": unmatched_samples})
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return jsonify({"ok": False, "error": "odds_sync_failed", "details": str(exc)}), 500


if __name__ == "__main__":
    app.run()

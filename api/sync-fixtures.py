"""Synchronise upcoming football_data_org fixtures into football_events_v4."""
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from flask import Flask, jsonify

app = Flask(__name__)

COMPETITIONS = {
    "FL1": "Ligue 1",
    "PL": "Premier League",
    "PD": "Primera Division",
    "BL1": "Bundesliga",
    "SA": "Serie A",
    "ELC": "Championship",
    "DED": "Eredivisie",
    "PPL": "Primeira Liga",
    "CL": "UEFA Champions League",
}
SPORT_KEYS = {
    "Ligue 1": "soccer_france_ligue_one",
    "Premier League": "soccer_epl",
    "Primera Division": "soccer_spain_la_liga",
    "Bundesliga": "soccer_germany_bundesliga",
    "Serie A": "soccer_italy_serie_a",
    "Championship": "soccer_efl_champ",
    "Eredivisie": "soccer_netherlands_eredivisie",
    "Primeira Liga": "soccer_portugal_primeira_liga",
    "UEFA Champions League": "soccer_uefa_champs_league",
}
HORIZON_DAYS = 60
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
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(t for t in re.split(r"[^a-z0-9]+", text) if t and t not in STOP)


def club_resolver():
    rows = request_json("club_name_aliases?select=source_name,club_id&source_system=eq.fixture_registry")
    exact = {}
    fuzzy = {}
    for row in rows:
        exact[row["source_name"]] = row["club_id"]
        fuzzy[normalize(row["source_name"])] = row["club_id"]
    return exact, fuzzy


def resolve(name, exact, fuzzy):
    return exact.get(name) or fuzzy.get(normalize(name))


@app.get("/api/sync-fixtures")
def sync_fixtures():
    api_key = os.environ.get("FOOTBALL_DATA_API_KEY", "")
    if not api_key:
        return jsonify({"ok": False, "error": "missing_football_data_api_key"}), 500
    try:
        now = datetime.now(timezone.utc)
        date_from = now.date().isoformat()
        date_to = (now + timedelta(days=HORIZON_DAYS)).date().isoformat()
        exact, fuzzy = club_resolver()
        fetched = inserted = unresolved = 0
        by_competition = {}
        for code, competition in COMPETITIONS.items():
            params = urllib.parse.urlencode({"dateFrom": date_from, "dateTo": date_to})
            req = urllib.request.Request(
                f"https://api.football-data.org/v4/competitions/{code}/matches?{params}",
                headers={"X-Auth-Token": api_key},
            )
            try:
                with urllib.request.urlopen(req, timeout=25) as response:
                    payload = json.load(response)
            except urllib.error.HTTPError as exc:
                return jsonify({"ok": False, "error": f"football_data_http_{exc.code}", "competition": code, "details": exc.read().decode(errors="replace")[:300]}), 502
            rows = []
            for match in payload.get("matches", []):
                kickoff = match.get("utcDate")
                home = match.get("homeTeam") or {}
                away = match.get("awayTeam") or {}
                if not kickoff or not home.get("name") or not away.get("name"):
                    continue
                home_id = resolve(home["name"], exact, fuzzy)
                away_id = resolve(away["name"], exact, fuzzy)
                if not home_id or not away_id:
                    unresolved += 1
                rows.append({
                    "source": "football_data_org",
                    "external_id": str(match["id"]),
                    "sport_key": SPORT_KEYS.get(competition),
                    "competition": competition,
                    "home_team": home["name"],
                    "away_team": away["name"],
                    "home_club_id": home_id,
                    "away_club_id": away_id,
                    "kickoff_at": kickoff.replace("Z", "+00:00"),
                    "kickoff_source_verified": True,
                    "status": "scheduled",
                    "status_verified": True,
                    "observed_at": now.isoformat(),
                    "fetched_at": now.isoformat(),
                    "active": True,
                })
            if rows:
                request_json(
                    "football_events_v4?on_conflict=source,external_id",
                    method="POST",
                    payload=rows,
                    extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
                )
            fetched += len(rows)
            inserted += len(rows)
            by_competition[competition] = len(rows)
        return jsonify({"ok": True, "window_days": HORIZON_DAYS, "date_from": date_from, "date_to": date_to, "fixtures_fetched": fetched, "fixtures_upserted": inserted, "fixtures_without_club_id": unresolved, "by_competition": by_competition})
    except RuntimeError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return jsonify({"ok": False, "error": "fixture_sync_failed", "details": str(exc)}), 500


if __name__ == "__main__":
    app.run()

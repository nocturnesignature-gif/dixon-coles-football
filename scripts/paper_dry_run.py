"""Read-only dry-run sandbox for the Alpha (singles) and Beta (combos) paper bots.

Never writes positions, never touches bankrolls, never activates the model.
It only reads post-fix forecasts and pre-match odds, simulates selection and
staking, and writes a local JSON report outside Supabase.

Usage:
    python scripts/paper_dry_run.py --bankroll 1000 --out reports/dry_run.json
"""
import argparse
import json
import math
import os
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

POST_FIX_SUFFIX = '-home-advantage-fix-v1'
ACCEPTED_ELIGIBILITY = ('eligible', 'unverified')
MAX_FORECAST_AGE_HOURS = 48
ALPHA_MIN_EDGE = 0.03
ALPHA_MIN_ODDS = 1.50
ALPHA_MAX_ODDS = 5.00
ALPHA_KELLY_FRACTION = 0.25
ALPHA_MAX_STAKE_PCT = 0.02
ALPHA_MAX_BETS = 5
BETA_MIN_EDGE = 0.02
BETA_MIN_COMBINED_ODDS = 2.00
BETA_MAX_LEGS = 3
BETA_FLAT_STAKE_PCT = 0.005


def read_all(table, select, order='id.asc'):
    base = os.environ.get('SUPABASE_URL', '').rstrip('/')
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '')
    if not base or not key:
        raise RuntimeError('missing_supabase_config')
    rows, offset = [], 0
    while True:
        url = f'{base}/rest/v1/{table}?select={select}&order={order}&limit=500&offset={offset}'
        req = urllib.request.Request(url, headers={'apikey': key, 'Authorization': f'Bearer {key}'})
        with urllib.request.urlopen(req, timeout=30) as response:
            page = json.load(response)
        rows.extend(page)
        if len(page) < 500:
            return rows
        offset += len(page)


def parse(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def vig_free(odds):
    total = sum(1.0 / o for o in odds.values())
    return {k: (1.0 / v) / total for k, v in odds.items()}, total - 1.0


def kelly_stake(probability, odds, bankroll):
    b = odds - 1.0
    if b <= 0:
        return 0.0
    full = (probability * odds - 1.0) / b
    if full <= 0:
        return 0.0
    return min(full * ALPHA_KELLY_FRACTION, ALPHA_MAX_STAKE_PCT) * bankroll


def build_candidates(now):
    forecasts = read_all('football_forecasts_v4', 'id,event_id,model_run_id,eligibility,predicted_at,recorded_at,home_probability,draw_probability,away_probability,kickoff_at_snapshot')
    odds = read_all('live_odds', 'event_id,provider,market,odds,captured_at,created_at')
    events = read_all('football_events_v4', 'id,external_id,home_team,away_team')
    names = {e['id']: e for e in events}
    snapshots = defaultdict(dict)
    for row in odds:
        if row.get('market') not in ('home', 'draw', 'away') or not row.get('odds') or float(row['odds']) <= 1:
            continue
        key = (row['event_id'], row['provider'], row['captured_at'])
        snapshots[key][row['market']] = float(row['odds'])
    usable = {key: prices for key, prices in snapshots.items() if len(prices) == 3}
    candidates, skipped = [], {'stale_forecast': 0, 'not_eligible': 0, 'no_complete_odds': 0, 'not_upcoming': 0}
    for f in forecasts:
        if f.get('eligibility') not in ACCEPTED_ELIGIBILITY:
            skipped['not_eligible'] += 1
            continue
        kickoff = parse(f['kickoff_at_snapshot'])
        if kickoff <= now:
            skipped['not_upcoming'] += 1
            continue
        recorded = parse(f['recorded_at'])
        age_hours = (now - recorded).total_seconds() / 3600.0
        if age_hours > MAX_FORECAST_AGE_HOURS:
            skipped['stale_forecast'] += 1
            continue
        external = names.get(f['event_id'], {}).get('external_id')
        if not external:
            continue
        best = None
        for (event, provider, captured), prices in usable.items():
            if event != external:
                continue
            captured_at = parse(captured)
            if captured_at < recorded or captured_at > kickoff:
                continue
            if best is None or captured_at > parse(best[1]):
                best = (prices, captured, provider)
        if best is None:
            skipped['no_complete_odds'] += 1
            continue
        fair, margin = vig_free(best[0])
        for market, probability in (('home', float(f['home_probability'])), ('draw', float(f['draw_probability'])), ('away', float(f['away_probability']))):
            price = best[0][market]
            candidates.append({'event_id': f['event_id'], 'external_id': external, 'home_team': names[f['event_id']].get('home_team'), 'away_team': names[f['event_id']].get('away_team'), 'market': market, 'model_probability': round(probability, 6), 'vig_free_market_probability': round(fair[market], 6), 'odds': price, 'provider': best[2], 'snapshot_at': best[1], 'kickoff_at': f['kickoff_at_snapshot'], 'forecast_age_hours': round(age_hours, 2), 'eligibility': f['eligibility'], 'edge': round(probability * price - 1.0, 6), 'market_margin': round(margin, 6)})
    return candidates, skipped


def alpha(candidates, bankroll):
    picks, used = [], set()
    for row in sorted(candidates, key=lambda r: -r['edge']):
        if len(picks) >= ALPHA_MAX_BETS:
            break
        if row['event_id'] in used:
            continue
        if row['edge'] < ALPHA_MIN_EDGE or not (ALPHA_MIN_ODDS <= row['odds'] <= ALPHA_MAX_ODDS):
            continue
        stake = kelly_stake(row['model_probability'], row['odds'], bankroll)
        if stake <= 0:
            continue
        used.add(row['event_id'])
        picks.append(dict(row, stake=round(stake, 2), stake_pct=round(stake / bankroll, 4), kelly_fraction=ALPHA_KELLY_FRACTION, reason='edge >= 3%, cotes 1.50-5.00, Kelly 1/4 plafonne a 2% du bankroll'))
    return picks


def beta(candidates):
    pool = [r for r in candidates if r['edge'] >= BETA_MIN_EDGE and r['odds'] >= 1.2]
    pool.sort(key=lambda r: -r['edge'])
    picks, used_events = [], set()
    while len(pool) >= 2:
        legs = []
        for row in pool:
            if row['event_id'] in used_events or any(l['event_id'] == row['event_id'] for l in legs):
                continue
            legs.append(row)
            if len(legs) == BETA_MAX_LEGS:
                break
        if len(legs) < 2:
            break
        combined = math.prod(l['odds'] for l in legs)
        if combined < BETA_MIN_COMBINED_ODDS:
            pool = [r for r in pool if r not in legs]
            continue
        for l in legs:
            used_events.add(l['event_id'])
        picks.append({'legs': [{k: l[k] for k in ('event_id', 'home_team', 'away_team', 'market', 'model_probability', 'vig_free_market_probability', 'odds', 'edge')} for l in legs], 'combined_odds': round(combined, 4), 'combined_probability': round(math.prod(l['model_probability'] for l in legs), 8), 'combined_edge': round(math.prod(l['model_probability'] for l in legs) * combined - 1.0, 6), 'stake_pct': BETA_FLAT_STAKE_PCT, 'reason': '2-3 selections edge >= 2%, cote combinee >= 2.00, mise fixe 0.5%'})
        pool = [r for r in pool if r['event_id'] not in used_events]
    return picks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bankroll', type=float, default=1000.0)
    parser.add_argument('--out', default='reports/paper_dry_run.json')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    candidates, skipped = build_candidates(now)
    report = {'generated_at': now.isoformat(), 'mode': 'dry_run_read_only', 'bankroll_reference': args.bankroll, 'selection_policy': {'accepted_eligibility': list(ACCEPTED_ELIGIBILITY), 'max_forecast_age_hours': MAX_FORECAST_AGE_HOURS, 'odds_snapshot_after_prediction': True, 'odds_snapshot_before_kickoff': True}, 'production_locks': {'experimental_unvalidated': True, 'calibration_validated': False, 'generate_paper_candidates_v1': 'inactive', 'paper_trading': 'disabled', 'bankrolls_touched': False}, 'candidates_scanned': len(candidates), 'skipped': skipped, 'alpha': alpha(candidates, args.bankroll), 'beta': beta(candidates), 'interpretation_limits': ['A single simulated win or loss does not validate the selection rule.', 'Probabilities are unvalidated and market references are pre-match snapshots, not closing lines.', 'Stakes are virtual and computed on a fixed reference bankroll of 1000; no position is written.']}
    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(f"dry-run: {len(candidates)} candidats, {len(report['alpha'])} paris Alpha, {len(report['beta'])} combines Beta -> {args.out}")


if __name__ == '__main__':
    main()

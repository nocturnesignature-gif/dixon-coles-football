"""Read-only post-match settlement for the Alpha (singles) and Beta (combo) dry runs.

Reads an immutable dry-run report, joins final scores from Supabase, and writes a
separate settlement report. Never writes positions, never touches bankrolls.

Score source: football_score_observations_v4 is keyed by external_id (not the
internal event uuid) and carries completed/home_score/away_score.

Usage:
    python scripts/settle_dry_run.py --input reports/dry_run_20261128.json --out reports/settlement_20261128.json
"""
import argparse
import json
import math
import os
import urllib.request
from datetime import datetime, timezone

EPSILON = 1e-12
LOCK_BLOCK = {
    'experimental_unvalidated': True,
    'calibration_validated': False,
    'generate_paper_candidates_v1': 'inactive',
    'paper_trading': 'disabled',
    'bankrolls_touched': False,
}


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


def outcome(home_score, away_score):
    if home_score > away_score:
        return 'home'
    if home_score < away_score:
        return 'away'
    return 'draw'


def load_results(external_ids):
    wanted = set(external_ids)
    rows = read_all('football_score_observations_v4', 'external_id,fetched_at,completed,home_score,away_score', order='fetched_at.asc')
    latest = {}
    for row in rows:
        if row.get('external_id') not in wanted or not row.get('completed'):
            continue
        if row.get('home_score') is None or row.get('away_score') is None:
            continue
        latest[row['external_id']] = row
    return {
        ext: {
            'home_score': int(row['home_score']),
            'away_score': int(row['away_score']),
            'outcome': outcome(int(row['home_score']), int(row['away_score'])),
            'observed_at': row.get('fetched_at'),
        }
        for ext, row in latest.items()
    }


def event_map():
    events = read_all('football_events_v4', 'id,external_id,status,kickoff_at,home_team,away_team')
    return {e['id']: e for e in events}


def quality_row(probability, won):
    p = float(probability)
    y = 1 if won else 0
    return {
        'model_probability': p,
        'y': y,
        'log_loss': -math.log(max(p, EPSILON)) if won else -math.log(max(1.0 - p, EPSILON)),
        'brier_contribution': (p - y) ** 2,
    }


def settle_single(pick, result):
    stake = float(pick.get('stake') or 0.0)
    odds = float(pick['odds'])
    base = {
        'event_id': pick['event_id'],
        'home_team': pick.get('home_team'),
        'away_team': pick.get('away_team'),
        'market': pick['market'],
        'odds': odds,
        'stake': round(stake, 2),
        'model_probability': round(float(pick['model_probability']), 6),
        'vig_free_market_probability': pick.get('vig_free_market_probability'),
        'edge': pick.get('edge'),
    }
    if result is None:
        return dict(base, status='pending', profit=0.0, actual_outcome=None), None
    won = result['outcome'] == pick['market']
    profit = stake * (odds - 1.0) if won else -stake
    return dict(
        base,
        status='won' if won else 'lost',
        actual_outcome=result['outcome'],
        home_score=result['home_score'],
        away_score=result['away_score'],
        profit=round(profit, 2),
    ), quality_row(pick['model_probability'], won)


def settle_combo(combo, bankroll, results, events):
    stake = round(float(combo.get('stake_pct') or 0.0) * bankroll, 2)
    legs, quality, pending = [], [], False
    for leg in combo['legs']:
        event = events.get(leg['event_id']) or {}
        result = results.get(event.get('external_id'))
        entry = {
            'event_id': leg['event_id'],
            'home_team': leg.get('home_team'),
            'away_team': leg.get('away_team'),
            'market': leg['market'],
            'odds': leg['odds'],
            'model_probability': leg['model_probability'],
            'edge': leg.get('edge'),
        }
        if result is None:
            pending = True
            legs.append(dict(entry, status='pending'))
            continue
        won = result['outcome'] == leg['market']
        legs.append(dict(entry, status='won' if won else 'lost', actual_outcome=result['outcome'], home_score=result['home_score'], away_score=result['away_score']))
        quality.append(quality_row(leg['model_probability'], won))
        if not won:
            return {'legs': legs, 'combined_odds': combo['combined_odds'], 'stake': stake, 'status': 'lost', 'profit': round(-stake, 2)}, quality
    if pending:
        return {'legs': legs, 'combined_odds': combo['combined_odds'], 'stake': stake, 'status': 'pending', 'profit': 0.0}, quality
    profit = stake * (float(combo['combined_odds']) - 1.0)
    return {'legs': legs, 'combined_odds': combo['combined_odds'], 'stake': stake, 'status': 'won', 'profit': round(profit, 2)}, quality


def summarise(rows, bankroll):
    settled = [r for r in rows if r['status'] in ('won', 'lost')]
    pending = [r for r in rows if r['status'] == 'pending']
    stake_total = sum(r['stake'] for r in settled)
    profit = sum(r['profit'] for r in settled)
    wins = len([r for r in settled if r['status'] == 'won'])
    return {
        'settled_positions': len(settled),
        'pending_positions': len(pending),
        'stake_total': round(stake_total, 2),
        'profit_net': round(profit, 2),
        'roi': round(profit / stake_total, 6) if stake_total else None,
        'hit_rate': round(wins / len(settled), 6) if settled else None,
        'bankroll_reference': bankroll,
        'bankroll_after_virtual': round(bankroll + profit, 2),
    }


def quality_summary(quality):
    if not quality:
        return {'samples': 0}
    n = len(quality)
    return {
        'samples': n,
        'mean_log_loss': round(sum(q['log_loss'] for q in quality) / n, 6),
        'mean_brier': round(sum(q['brier_contribution'] for q in quality) / n, 6),
        'hit_rate': round(sum(q['y'] for q in quality) / n, 6),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', required=True)
    parser.add_argument('--out', default=None)
    args = parser.parse_args()

    with open(args.input, 'r', encoding='utf-8') as handle:
        archive = json.load(handle)

    bankroll = float(archive.get('bankroll_reference') or 1000.0)
    alpha_picks = archive.get('alpha') or []
    beta_combos = archive.get('beta') or []

    events = event_map()
    external_ids = set()
    for pick in alpha_picks:
        event = events.get(pick['event_id']) or {}
        if event.get('external_id'):
            external_ids.add(event['external_id'])
    for combo in beta_combos:
        for leg in combo['legs']:
            event = events.get(leg['event_id']) or {}
            if event.get('external_id'):
                external_ids.add(event['external_id'])

    results = load_results(external_ids)

    alpha_rows, alpha_quality = [], []
    for pick in alpha_picks:
        event = events.get(pick['event_id']) or {}
        row, quality = settle_single(pick, results.get(event.get('external_id')))
        alpha_rows.append(row)
        if quality:
            alpha_quality.append(quality)

    beta_rows, beta_quality = [], []
    for combo in beta_combos:
        row, quality = settle_combo(combo, bankroll, results, events)
        beta_rows.append(row)
        beta_quality.extend(quality)

    out = args.out
    if out is None:
        stamp = (archive.get('generated_at') or '')[:10].replace('-', '') or datetime.now(timezone.utc).strftime('%Y%m%d')
        out = f'reports/settlement_{stamp}.json'

    report = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'mode': 'settlement_read_only',
        'source_report': args.input,
        'source_generated_at': archive.get('generated_at'),
        'bankroll_reference': bankroll,
        'bankrolls_mutated': False,
        'production_locks': dict(LOCK_BLOCK),
        'results_joined': len(results),
        'unresolved_events': sorted(external_ids - set(results)),
        'alpha': alpha_rows,
        'beta': beta_rows,
        'summary': {
            'alpha': summarise(alpha_rows, bankroll),
            'beta': summarise(beta_rows, bankroll),
            'combined': summarise(alpha_rows + beta_rows, bankroll),
        },
        'quality': {
            'alpha': quality_summary(alpha_quality),
            'beta': quality_summary(beta_quality),
        },
        'interpretation_limits': [
            'Settlement scores come from the latest completed observation per event; postponed or cancelled matches stay pending.',
            'A single settled report does not validate the selection rule or prove CLV.',
            'Profit is virtual and computed against the reference bankroll; no real position or bankroll is touched.',
        ],
    }

    os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
    with open(out, 'w', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    combined = report['summary']['combined']
    print(f"settlement: {combined['settled_positions']} reglees, {combined['pending_positions']} pending, profit {combined['profit_net']}, roi {combined['roi']} -> {out}")


if __name__ == '__main__':
    main()

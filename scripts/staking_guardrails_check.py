"""Offline staking guardrail analysis on the walk-forward backtest.

Two blocks:
  1. Exposure and sizing on every prediction (no odds required).
  2. Profit/loss, locked behind a 100-match minimum and a valid odds file.

Nothing here writes to the database or touches production flags. Alpha and
Beta remain paused at 1,000.00, and calibration_validated stays false.

Run: python scripts/staking_guardrails_check.py
Optional: python scripts/staking_guardrails_check.py --odds odds.csv
"""

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PREDICTIONS = ROOT / "reports" / "backtest_predictions.csv"

KELLY_FRACTION = 0.25
STAKE_CAP = 0.02
ASSUMED_EDGE = 0.05
MIN_PL_MATCHES = 100

EMPIRICAL_BUCKETS = [
    (0.30, 0.40, 0.3299),
    (0.40, 0.50, 0.4383),
    (0.50, 0.65, 0.5363),
    (0.65, 1.01, 0.6349),
]


def empirical_rate(probability: float) -> float:
    for low, high, rate in EMPIRICAL_BUCKETS:
        if low <= probability < high:
            return rate
    return probability


def kelly_stake(probability: float, odds: float) -> float:
    b = odds - 1.0
    if b <= 0:
        return 0.0
    edge = probability * odds - 1.0
    if edge <= 0:
        return 0.0
    fraction = edge / b * KELLY_FRACTION
    return min(fraction, STAKE_CAP)


def exposure_block(frame: pd.DataFrame) -> None:
    rows = []
    for row in frame.itertuples(index=False):
        probabilities = {"home": row.p_home, "draw": row.p_draw, "away": row.p_away}
        pick = max(probabilities, key=probabilities.get)
        probability = probabilities[pick]
        odds = (1.0 + ASSUMED_EDGE) / probability
        raw_stake = kelly_stake(probability, odds)
        anchored_stake = kelly_stake(empirical_rate(probability), odds)
        rows.append({
            "pick": pick,
            "probability": probability,
            "raw_stake": raw_stake,
            "anchored_stake": anchored_stake,
            "filtered_draw": pick == "draw",
        })

    analysis = pd.DataFrame(rows)
    active = analysis[analysis["raw_stake"] > 0]

    print("=== Exposure and sizing (backtest predictions) ===")
    print(f"assumed edge on raw probability: +{ASSUMED_EDGE:.1%} (simulation only, no odds claim)")
    print(f"candidates with positive raw Kelly: {len(active)} / {len(analysis)} "
          f"({len(active) / len(analysis):.1%})")
    print(f"draw picks: {(analysis['pick'] == 'draw').sum()} "
          f"({(analysis['pick'] == 'draw').mean():.1%} of matches)")
    print(f"mean raw stake: {active['raw_stake'].mean():.3%}")
    print(f"mean anchored stake: {active['anchored_stake'].mean():.3%}")
    cap_hits = int((active['raw_stake'] >= STAKE_CAP - 1e-12).sum())
    print(f"stake cap hit (2%): {cap_hits} ({cap_hits / len(active):.1%})")
    print(f"max raw stake: {active['raw_stake'].max():.3%}")
    print(f"mean exposure if all candidates bet: {active['raw_stake'].sum() / len(analysis):.3%} of bankroll")
    reduction = 1 - active["anchored_stake"].sum() / active["raw_stake"].sum()
    print(f"total stake reduction from empirical anchoring: {reduction:.1%}")
    print(f"candidates removed by empirical anchoring: "
          f"{(active['anchored_stake'] == 0).sum()} "
          f"({(active['anchored_stake'] == 0).mean():.1%})")

    draws = active[active["pick"] == "draw"]
    print(f"draw candidates kept: {len(draws)}; stake removed by draw filter: "
          f"{draws['raw_stake'].sum() / active['raw_stake'].sum():.1%} of total")


def pl_block(odds_path: str | None) -> None:
    print("\n=== Profit/loss block ===")
    if not odds_path:
        print(f"No odds file supplied. Minimum required: {MIN_PL_MATCHES} matches with "
              f"closing 1X2 odds and results. Available: 0. P/L not computed.")
        return

    odds = pd.read_csv(odds_path)
    required = {"date", "home", "away", "odds_home", "odds_draw", "odds_away", "actual"}
    missing = required - set(odds.columns)
    if missing:
        print(f"Odds file missing columns: {sorted(missing)}. P/L not computed.")
        return

    print(f"matches with closing odds: {len(odds)}")
    if len(odds) < MIN_PL_MATCHES:
        print(f"Insufficient sample: {len(odds)} < {MIN_PL_MATCHES}. "
              "P/L intentionally not computed to avoid reading noise as signal.")
        return

    stake = STAKE_CAP
    pnl = 0.0
    for row in odds.itertuples(index=False):
        prices = {"home": row.odds_home, "draw": row.odds_draw, "away": row.odds_away}
        if row.actual in prices:
            pnl += stake * (prices[row.actual] - 1.0)
        else:
            pnl -= stake
    print(f"flat 2% stake P/L over {len(odds)} matches: {pnl:+.2f} units")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--odds", default=None, help="CSV with closing 1X2 odds and results")
    args = parser.parse_args()

    if not PREDICTIONS.exists():
        raise SystemExit("Run the backtest workflow first to produce backtest_predictions.csv")

    frame = pd.read_csv(PREDICTIONS)
    exposure_block(frame)
    pl_block(args.odds)

    print("\nproduction locks unchanged: calibration_validated=false, "
          "paper trading disabled, bankrolls untouched at 1,000.00")


if __name__ == "__main__":
    main()

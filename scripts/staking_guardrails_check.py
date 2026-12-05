"""Offline staking guardrail analysis on the walk-forward backtest.

Two blocks:
  1. Exposure and sizing on every prediction (no odds required).
  2. Profit/loss, locked behind a 100-match minimum and a valid odds file.

METHOD NOTE: the exposure block uses synthetic odds derived from the raw
probability plus a fixed ASSUMED_EDGE of +5%. Every sizing figure, including
the 34% stake reduction, is conditional on that assumption. It is a prudence
bound, not a return estimate, and it does not replace real closing odds.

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

ANCHOR_MIN = 0.65
BLEND = 0.5
FLOOR_RATIO = 0.90
DRAW_DECAY = 0.5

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


def calibrated_probability(probability: float) -> float:
    """Blend raw and empirical rates above the threshold, floored at 90% raw."""
    if probability < ANCHOR_MIN:
        return probability
    blended = (1.0 - BLEND) * probability + BLEND * empirical_rate(probability)
    return max(blended, FLOOR_RATIO * probability)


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
        anchoring_applies = probability >= ANCHOR_MIN
        adjusted = calibrated_probability(probability)
        adjusted_stake = kelly_stake(adjusted, odds)
        final_stake = adjusted_stake * (DRAW_DECAY if pick == "draw" else 1.0)
        rows.append({
            "pick": pick,
            "probability": probability,
            "anchoring_applies": anchoring_applies,
            "raw_stake": raw_stake,
            "anchored_stake": adjusted_stake,
            "final_stake": final_stake,
        })

    analysis = pd.DataFrame(rows)
    active = analysis[analysis["raw_stake"] > 0]
    anchored = analysis[analysis["anchoring_applies"]]

    print("=== Exposure and sizing (backtest predictions) ===")
    print(f"METHOD NOTE: odds are synthetic; stake sizes are conditional on "
          f"ASSUMED_EDGE = +{ASSUMED_EDGE:.1%} and are a prudence bound, not a P/L estimate.")
    print(f"anchoring: threshold p >= {ANCHOR_MIN:.0%}, blend {BLEND:.0%} empirical / "
          f"{1 - BLEND:.0%} raw, floor {FLOOR_RATIO:.0%} of raw; draw decay x{DRAW_DECAY:.2f}")
    print(f"candidates with positive raw Kelly: {len(active)} / {len(analysis)} "
          f"({len(active) / len(analysis):.1%})")
    print(f"candidates in anchoring range: {len(anchored)} "
          f"({len(anchored) / len(analysis):.1%} of matches)")
    live = analysis[analysis["final_stake"] > 0]
    print(f"candidates still staked after guardrails: {len(live)} "
          f"({len(live) / len(analysis):.1%}); removed: {len(analysis) - len(live)}")
    print(f"draw picks: {(analysis['pick'] == 'draw').sum()} "
          f"({(analysis['pick'] == 'draw').mean():.1%} of matches)")
    print(f"mean raw stake: {active['raw_stake'].mean():.3%}")
    print(f"mean anchored stake (all candidates): {active['anchored_stake'].mean():.3%}")
    print(f"mean final stake: {live['final_stake'].mean():.3%}")
    cap_raw = int((active['raw_stake'] >= STAKE_CAP - 1e-12).sum())
    cap_final = int((live['final_stake'] >= STAKE_CAP - 1e-12).sum())
    print(f"stake cap hit (2%) raw: {cap_raw} ({cap_raw / len(active):.1%})")
    print(f"stake cap hit (2%) after guardrails: {cap_final} ({cap_final / len(live):.1%})")
    print(f"max raw stake: {active['raw_stake'].max():.3%}")
    print(f"max final stake: {live['final_stake'].max():.3%}")
    print(f"mean exposure if all candidates bet: {live['final_stake'].sum() / len(analysis):.3%}"
          " of bankroll")
    reduction = 1 - live["final_stake"].sum() / active["raw_stake"].sum()
    print(f"total stake reduction from guardrails: {reduction:.1%}")

    in_range = active[active["anchoring_applies"]]
    if len(in_range):
        print(f"mean stake reduction inside 65-101% range: "
              f"{1 - in_range['anchored_stake'].sum() / in_range['raw_stake'].sum():.1%}")

    draws = active[active["pick"] == "draw"]
    print(f"draw candidates kept at half stake: {len(draws)}; stake removed by draw decay: "
          f"{draws['raw_stake'].sum() * (1 - DRAW_DECAY) / active['raw_stake'].sum():.1%} of total")


def pl_block(odds_path: str | None) -> None:
    print("\n=== Profit/loss block ===")
    print("This block requires real closing odds and is never fed by the synthetic "
          "prices used above.")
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

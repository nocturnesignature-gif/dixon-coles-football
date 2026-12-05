"""Offline validation of the per-outcome recalibration.

Reads reports/backtest_predictions.csv, applies the optional calibration
with the flag forced on, and compares log loss, Brier and per-pick gaps
against the raw probabilities. Never touches production tables or flags.

Run: python scripts/calibration_outcome_check.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.calibration_by_outcome import (
    OUTCOME_EXPONENTS,
    calibration_status,
    recalibrate_probabilities,
)

PREDICTIONS = ROOT / "reports" / "backtest_predictions.csv"


def score(frame, probs):
    actual = frame["actual"].to_numpy()
    onehot = np.zeros_like(probs)
    onehot[np.arange(len(actual)), [{"home": 0, "draw": 1, "away": 2}[a] for a in actual]] = 1.0
    log_loss = float(-np.mean(np.sum(onehot * np.log(np.clip(probs, 1e-12, 1)), axis=1)))
    brier = float(np.mean(np.sum((probs - onehot) ** 2, axis=1)))
    return log_loss, brier


def pick_gaps(frame, probs):
    names = np.array(["home", "draw", "away"])
    top = probs.argmax(axis=1)
    result = {}
    for index, name in enumerate(names):
        mask = top == index
        if not mask.any():
            continue
        predicted = float(probs[mask, index].mean())
        observed = float((frame["actual"].to_numpy()[mask] == name).mean())
        result[name] = {
            "matches": int(mask.sum()),
            "predicted": round(predicted, 4),
            "observed": round(observed, 4),
            "gap_points": round((predicted - observed) * 100, 2),
        }
    return result


def main():
    if not PREDICTIONS.exists():
        raise SystemExit("Run the backtest workflow first to produce backtest_predictions.csv")

    frame = pd.read_csv(PREDICTIONS)
    raw = frame[["p_home", "p_draw", "p_away"]].to_numpy(dtype=float)
    calibrated = np.array([
        list(recalibrate_probabilities(row[0], row[1], row[2], enabled=True).values())
        for row in raw
    ])

    print("status:", calibration_status())
    print("exponents:", OUTCOME_EXPONENTS)

    for label, probs in (("raw", raw), ("calibrated", calibrated)):
        log_loss, brier = score(frame, probs)
        print(f"\n{label}: log_loss={log_loss:.5f} brier={brier:.5f}")
        for name, stats in pick_gaps(frame, probs).items():
            print(f"  {name}: n={stats['matches']} predicted={stats['predicted']:.3f} "
                  f"observed={stats['observed']:.3f} gap={stats['gap_points']:+.2f} pts")

    drift = np.abs(calibrated.sum(axis=1) - 1.0).max()
    print(f"\nmax renormalisation drift: {drift:.2e}")
    assert drift < 1e-9, "probabilities must sum to 1"


if __name__ == "__main__":
    main()

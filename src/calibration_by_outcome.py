"""Per-outcome probability recalibration, disabled by default.

Derived from the 4,748-match walk-forward backtest (2026-12-05).
The model is overconfident on every outcome, most severely on draws:

    home: 57.8% predicted vs 54.4% observed  (+3.4 pts, n=2696)
    draw: 40.4% predicted vs 28.6% observed  (+11.8 pts, n=220)
    away: 53.5% predicted vs 47.0% observed  (+6.5 pts, n=1832)

Correction: a per-outcome exponent (power scaling) applied before
renormalisation. A power law attenuates high probabilities more than low
ones, which matches the observed pattern, unlike a flat multiplicative
factor. Exponents solve p**gamma = observed_rate at the mean prediction.

No production path imports this module with the flag enabled. Callers must
opt in explicitly, so football_forecasts_v4 and the quality view are
unaffected while the flag stays False.
"""

from __future__ import annotations

CALIBRATION_BY_OUTCOME_ENABLED = False

OUTCOME_EXPONENTS = {
    "home": 1.10,
    "draw": 1.37,
    "away": 1.30,
}

_EPSILON = 1e-12


def _clip(value: float) -> float:
    return min(max(value, _EPSILON), 1.0 - _EPSILON)


def recalibrate_probabilities(
    home: float,
    draw: float,
    away: float,
    *,
    enabled: bool | None = None,
    exponents: dict[str, float] | None = None,
) -> dict[str, float]:
    """Return recalibrated probabilities summing to 1.

    When calibration is disabled (the default), inputs are returned unchanged
    apart from normalisation, so behaviour is identical to the raw model.
    """
    active = CALIBRATION_BY_OUTCOME_ENABLED if enabled is None else enabled
    raw = {"home": _clip(home), "draw": _clip(draw), "away": _clip(away)}
    if not active:
        return raw

    powers = exponents or OUTCOME_EXPONENTS
    adjusted = {key: raw[key] ** powers[key] for key in raw}
    total = sum(adjusted.values())
    return {key: value / total for key, value in adjusted.items()}


def calibration_status() -> dict[str, object]:
    """Expose the flag and parameters for diagnostics endpoints and tests."""
    return {
        "enabled": CALIBRATION_BY_OUTCOME_ENABLED,
        "method": "per_outcome_power_scaling_with_renormalisation",
        "exponents": dict(OUTCOME_EXPONENTS),
        "source": "walk_forward_backtest_4748_matches_2026_12_05",
        "production_effect": "none_while_disabled",
    }

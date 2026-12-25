# Correctif n°8 : journalisation des routes qualité (25 décembre 2026)

Complément du journal `docs/prospective-protocol.md` (Correctif n°7 et point ouvert sur le 502 de `quality.html`). Document de traçabilité : il ne modifie aucun code.

## Changement

- **PR #46 (squash, commit `68d4dd9`, tête `01a93ff`) :** ajout de `logging` dans les quatre routes lues par `quality.html` : `api/quality.py`, `api/validation-health.py`, `api/matching-diagnostics.py` et `api/model-shadow-comparison.py` (commits `cb90618`, `639f360`, `7b899a2`, `01a93ff`).
- `read_view` journalise la vue, le type d'exception et le code HTTP, puis relance l'exception.
- Les `except` menant au 502 journalisent la route et le type d'exception.
- Les réponses, les codes HTTP, les calculs et les garde-fous ne changent pas. Aucun secret ni URL n'est journalisé.

## Garde-fous inchangés

- `calibration_validated = false`, `CALIBRATION_BY_OUTCOME_ENABLED = False`.
- Paris, paper-trading, alertes et génération de candidats désactivés.
- Cagnottes Alpha et Beta à 1 000,00.

## Limites

- Code non exécuté avant fusion ; déploiement Vercel non vérifié.
- Le 502 de `quality.html` reste non diagnostiqué : les journaux ne sont lisibles que dans Vercel, dont l'accès à l'équipe `diabyyaakouba-5710` est refusé.

## Retour arrière

Annuler le commit `68d4dd9`.

## Point ouvert

Après déploiement et accès Vercel, lire les journaux pour identifier la route et le type d'exception à l'origine du 502, puis traiter la cause dans une PR séparée.

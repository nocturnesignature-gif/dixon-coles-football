# Référence de calibration des garde-fous de staking

Document de référence pour l'analyse hors ligne `scripts/staking_guardrails_check.py`. Il décrit les paramètres retenus, la justification de chacun et les limites de lecture des chiffres produits. Il ne modifie ni le code de production, ni les tables, ni les verrous.

## Paramètres retenus

| Paramètre | Valeur | Rôle |
|---|---|---|
| `KELLY_FRACTION` | 0.25 | Quart de Kelly, dimensionnement conservateur |
| `STAKE_CAP` | 0.02 | Plafond de mise à 2 % de bankroll |
| `ANCHOR_MIN` | 0.65 | Ancrage empirique limité à la tranche 65-101 % |
| `BLEND` | 0.5 | Mélange 50 % probabilité brute / 50 % taux empirique |
| `FLOOR_RATIO` | 0.90 | Plancher anti-extinction à 90 % de la probabilité brute |
| `DRAW_DECAY` | 0.5 | Picks nuls joués à demi-mise |
| `ASSUMED_EDGE` | 0.05 | Edge fixe utilisé pour construire des cotes synthétiques |
| `MIN_PL_MATCHES` | 100 | Seuil minimal avant tout calcul de P/L |

## Justification de chaque garde-fou

L'ancrage est restreint à la tranche 65-101 %, la seule où l'écart entre probabilité annoncée et taux observé est important (75,5 % contre 63,5 %, soit environ 12 points). Les tranches basses sont déjà proches du taux réel et n'ont pas besoin d'être corrigées.

Le mélange 50/50 modère la mise sur les favoris sans l'annuler. Il fait passer le plafond de 2 % de 1 233 cas (26,0 %) à 25 cas (0,6 %), ce qui rend au plafond son rôle de filet de sécurité plutôt que de régulateur principal.

Le plancher à 90 % évite qu'une probabilité soit écrasée par la seule correction empirique. Sur cotes synthétiques, il est inerte : la cote vaut `1.05 * p_raw`, donc l'edge n'est positif qu'au-delà de `p_raw / 1.05`, soit environ 95,2 % de la probabilité brute. Un plancher à 90 % reste sous ce seuil, et ne peut donc pas réintégrer les candidats annulés par l'hypothèse d'edge fixe. Il est néanmoins conservé comme garde-fou de production, où les cotes réelles varient match par match.

Le filtre nul protège la catégorie la plus mal triée (40,4 % annoncés contre 28,6 % observés). En décote de moitié, il ne retire que 1,4 % du volume total tout en couvrant 220 picks.

## Artefact de simulation

Les chiffres de référence suivants reposent sur `ASSUMED_EDGE = 0.05` :

- 3 933 candidats conservés sur 4 748 (82,8 %), 815 annulés.
- Réduction globale de mise de 34,0 %.
- Réduction de 86,5 % dans la tranche 65-101 %.
- Plafond de 2 % touché dans 25 cas (0,6 %) après garde-fous, contre 1 233 (26,0 %) avant.
- Mise moyenne finale de 1,076 %, exposition moyenne de 0,891 % de bankroll.

Ces valeurs constituent une borne haute de prudence, pas une estimation de rendement. Les 815 annulations proviennent de la contradiction entre la cote synthétique, qui encode un edge fixe, et le mélange, qui abaisse la probabilité. Elles ne se reproduiront pas telles quelles avec de vraies cotes de clôture.

## État des verrous

- `calibration_validated` reste à `false`.
- Statut du modèle : `experimental_unvalidated`.
- `CALIBRATION_BY_OUTCOME_ENABLED` reste à `False`.
- `generate_paper_candidates_v1` reste inactif.
- Paris et paper-trading désactivés.
- Alpha et Beta en pause à 1 000,00 chacun, `bankrolls_touched = false`.
- L'historique append-only n'est jamais modifié.

## Jalons de validation prospective

- 300 matchs de cohorte post-correctif (77 notés à ce stade).
- 200 références marché.
- 200 paires CLV (87 actuellement).
- 100 matchs avec cotes de clôture pour activer le bloc P/L (30 recoupés aujourd'hui).
- Deux fenêtres de 100 matchs.

Aucun de ces jalons ne lève un verrou à lui seul. La calibration reste expérimentale tant que la validation prospective n'est pas complète.

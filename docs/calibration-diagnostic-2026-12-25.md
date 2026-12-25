# Diagnostic exploratoire de calibration (25 décembre 2026)

Document de traçabilité, complémentaire de `docs/prospective-protocol.md`. Il ne modifie aucun code, aucune donnée en base et aucun garde-fou. Le diagnostic est exploratoire : il ne constitue pas un critère de décision.

## Garde-fous inchangés

- `calibration_validated = false`.
- `CALIBRATION_BY_OUTCOME_ENABLED = False`.
- `BETS_ENABLED = False`.
- Paris, paper-trading et alertes désactivés.
- Cagnottes Alpha et Beta à 1 000,00 (`bankrolls_touched = false`).

## Périmètre et méthode

- Source : vue `football_quality_samples_deduplicated_v1`, lue en lecture seule, filtrée sur les versions suffixées `-home-advantage-fix-v1`. Elle retient la prévision la plus ancienne enregistrée avant le coup d'envoi (`earliest_recorded_pre_kickoff_forecast_v1`).
- Effectif : 98 matchs, dont 20 avec référence marché. Fréquences observées : domicile 45,9 %, nul 22,4 %, extérieur 31,6 %.
- Méthode : régression logistique de l'issue sur le log-odds prévu (pente et ordonnée), biais global à pente imposée à 1, et bootstrap sur les matchs (2 000 rééchantillonnages) pour l'estimation groupée. Tableaux de fiabilité en quatre tranches de 24 à 25 matchs.
- Le périmètre de 98 matchs diffère de celui de 307 matchs retenus et d'une requête indépendante (331 matchs avec résultat, 373 prévisions). Ces périmètres n'ont pas été réconciliés ; la vue dédupliquée reste la référence unique pour la cohorte post-correctif.

## Résultats

| Issue | Pente (IC 95 %) | Ordonnée (IC 95 %) | Biais global (IC 95 %) |
|---|---|---|---|
| Domicile | 0,81 (0,22 à 1,40) | 0,09 (−0,36 à 0,54) | +0,15 (−0,28 à 0,57) |
| Nul | 1,02 (−0,93 à 2,98) | −0,05 (−2,34 à 2,24) | −0,07 (−0,55 à 0,40) |
| Extérieur | 1,39 (0,64 à 2,13) | 0,13 (−0,50 à 0,76) | −0,10 (−0,55 à 0,35) |
| Groupé | 1,11 (0,48 à 1,76) | 0,07 (−0,25 à 0,62) | |

ECE à quatre tranches : domicile 0,099, nul 0,043, extérieur 0,039.

## Lecture

- Aucune validation. Les intervalles couvrent aussi bien la sur-confiance que la sous-confiance ; 11 des 12 tranches de fiabilité sont dans le bruit statistique.
- Point de suivi unique : Extérieur, tranche 1 (probabilité moyenne 14,7 %, fréquence observée 4,0 %, soit 1 sur 25, écart −0,107 ± 0,08). Il n'est pas exploitable isolément sur 12 tranches. Aucune recalibration et aucun changement de seuil n'en découlent.
- Les seuils pré-enregistrés (log loss <= 1,0986, Brier <= 0,6667) correspondent à une prévision uniforme à un tiers par issue. Ils ne mesurent pas la calibration.

## Report

- Le bootstrap apparié sur les références marché est différé : aucune lecture SELECT supplémentaire tant que la cohorte n'approche pas des 200 références requises (20 aujourd'hui).
- Les tableaux de fiabilité et ce diagnostic seront recalculés au même périmètre quand la cohorte aura grossi.

## Traçabilité

- PR #35 et PR #36 (24 décembre 2026) : fusionnées ; voir Correctifs n°4 et n°5 du journal.
- PR #39 (25 décembre 2026) : `sync-odds.yml` ; voir Correctif n°6. PR #40 : mise à jour du journal sur la PR #39.
- PR #41 : alignement de l'étiquette de sélection de la qualité ; voir Correctif n°7. PR #42 : journal de la PR #41.
- Écarts restants, non traités ici : `api/index.py` conserve l'ancienne étiquette de calibration ; `api/strategies.py` annonce `calibration_applied: True` ; le HTTP 502 de `quality.html` n'est pas diagnostiqué (journaux Vercel inaccessibles) ; l'étiquette `latest_` ou `earliest_` doit rester alignée entre la vue, `api/quality.py` et `quality.html`.

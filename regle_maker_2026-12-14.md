# Règle FIGÉE : favori en maker à t=14m00 (écrite le 14/12/2026 vers 11:46 UTC)

Hypothèse secondaire. L'hypothèse principale reste le test favori taker de `audit_sol.py`.
Aucune donnée de la période testée n'existait au moment de l'écriture. Ne rien modifier ensuite.

## Données
Fichiers de `recorder_v4.py` (`data_v4/`), seulement les créneaux avec `ts >= 1797250500` (14/12/2026 12:15 UTC).

## Décision à t = ts + 840 s (heure serveur, colonne `t_srv_ms`)
- Utiliser la dernière ligne de `snap_<ts>.csv` avec `t_srv_ms <= t` et datant de 1 s au plus.
- Favori : Up si le mid Up est >= 0,5, sinon Down (avec le carnet Down).
- Créneau retenu si le mid du favori est dans [0,65 ; 0,92].
- Ordre virtuel : achat au meilleur bid `b` du favori, actif de t+0,5 s à t+30 s, puis annulé.

## Exécution (au moins une condition entre t+0,5 s et t+30 s)
- un trade sur le token favori à un prix strictement inférieur à `b` ;
- un trade sur le token opposé à un prix strictement supérieur à `1-b` ;
- le meilleur ask du favori descend à `b` ou moins.

## Exclusions (à compter et afficher)
`pm_age_ms > 2000` à t, bid ou ask absent, trou de plus de 2 s entre deux lignes pendant la fenêtre,
résultat officiel inconnu (`outcomes.csv`, sinon Gamma avec `closed=true`).

## Mesure
- PnL/share d'un ordre exécuté = gain (1 ou 0) - b - 0,01*b*(1-b). Stress : coefficient 0,07.
- Les frais maker réels n'ont pas été vérifiés.
- Afficher : créneaux retenus, exécutions, taux d'exécution, PnL moyen, erreur-type, IC95 bootstrap
  (3000 tirages, graine 1), et le PnL qu'auraient eu les ordres NON exécutés (mesure de la sélection adverse).

## Décision
- Conclure seulement à partir de 150 ordres exécutés.
- Piste candidate seulement si la borne basse de l'IC95 (coefficient 0,01) est > 0. Sinon abandon.
- Deux hypothèses sont testées en parallèle : un succès ici seul demande une confirmation sur de nouvelles données.

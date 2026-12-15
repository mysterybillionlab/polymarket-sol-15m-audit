# Résultat : calibration par catégorie (15/12/2026)

## Application de la règle figée (`regle_calibration_2026-12-15.md`)
57 cases testables, 2 passent la découverte et la confirmation. Les deux : T-1 jour, prix 0,10 à 0,30, les deux côtés.
Gain par share avec 2 c de spread (période de confirmation) :

| Case | Paris | Prix moyen | Fréquence de gain | Gain/share | Borne basse |
|---|---|---|---|---|---|
| Toutes catégories | 801 | 0,197 | 0,253 | +3,2 c | +0,1 c |
| Météo | 143 | 0,201 | 0,301 | +7,9 c | +0,5 c |

## Contrôle après coup (hors règle) : ces deux résultats sont des artefacts
Le filtre « volume total >= 10 000 $ » utilise le volume **final**. Un outsider qui gagne attire des échanges et entre
plus facilement dans l'échantillon. Dans 350 événements des mêmes cases, avec tous leurs marchés :

| Marchés à T-1 jour, prix 0,10 à 0,30 | Prix | Fréquence de gain | Gain/share (2 c) |
|---|---|---|---|
| Tous | 0,200 | 0,200 | -2,7 c |
| Volume final >= 10 000 $ (comme l'étude) | 0,209 | 0,291 | +5,7 c |
| Volume final < 10 000 $ (exclus) | 0,194 | 0,135 | -8,6 c |

En météo : 0,224 sur tous les marchés (contre 0,321 avec le filtre et 0,055 pour les exclus). Sans le filtre, les prix
sont bien calibrés dans cette tranche. **Aucun avantage.**

Limites du contrôle : échantillon de 350 événements, quelques prix manquants (limite de débit), fait après avoir vu le
résultat. Reproduire : `python calibration_diag_volume.py`.

## Suite
Le test en temps réel prévu par la règle tourne quand même (`regle_calibration_temps_reel_2026-12-15.md`,
`calibration_temps_reel.py`) : volume et prix vendeur connus au moment du pari. On s'attend à ne rien trouver.

## Leçon
La règle était écrite d'avance et le résultat passait sur une période de confirmation : cela n'a pas suffi, parce que
le biais était dans la construction de l'échantillon et se répétait sur les deux périodes. La limite était notée dans
la règle, son ampleur ne l'était pas.

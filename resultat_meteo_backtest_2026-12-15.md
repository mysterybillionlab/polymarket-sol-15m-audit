# Résultat du backtest météo (règle figée `regle_meteo_backtest_2026-12-15.md`)

Calculé le 15/12/2026. Lecture seule, aucun ordre réel. Détail chiffré : `results/meteo_backtest_20261215_153859.csv`.

## Verdict : abandon
Les prévisions météo publiques (moyenne de trois modèles, ECMWF IFS, GFS, ICON) ne battent pas le prix des marchés « température
maximale » : elles perdent de l'argent, même avec les hypothèses les plus favorables.

## Données
- 2 448 événements (ville et jour), du 25/10 au 14/12/2026 : 1 248 pour l'ajustement (jusqu'au 19/11), 1 200 pour la confirmation
  (à partir du 20/11). 13 179 prix téléchargés, tous valides (aucun point plus vieux que 6 h).
- Prévisions : Open-Meteo Previous Runs API, prévision d'il y a 48 h (N = 2, sans fuite) ou d'il y a 24 h (N = 1, optimiste).
- Prix d'achat supposé : dernier prix + spread supposé (pas de carnet historique).

## Résultats en confirmation (un pari par événement, gain espéré >= 5 c)
| Variante | Paris | Prix payé | Gagné | Gain par share | Borne basse |
|---|---|---|---|---|---|
| **B (biais par station), N = 2, spread 0,02 : DÉCISIF** | 1 147 | 0,451 | 0,403 | **-5,0 c** (±1,4) | -7,7 c |
| B, N = 1 (optimiste) | 1 122 | 0,414 | 0,369 | -4,7 c | -7,3 c |
| A (biais unique), N = 2 | 1 166 | 0,479 | 0,443 | -3,7 c | -6,4 c |
| A, N = 1 | 1 143 | 0,472 | 0,432 | -4,2 c | -6,9 c |
| B, N = 2, spread 0 | 1 176 | 0,432 | 0,405 | -3,0 c | -5,6 c |
| B, N = 2, spread 0,04 | 1 107 | 0,471 | 0,403 | -7,0 c | -9,7 c |

Les trois modèles pris séparément perdent aussi (-3,6 c à -4,4 c). En échantillon (ajustement) : -2,1 c.

## Pourquoi
- Tranche gagnante : le marché choisit la bonne tranche dans 51,9 % des cas, le modèle dans 38,6 % (1 146 événements).
- Erreur de prévision (centre de la tranche gagnante moins prévision) : écart type 1,33 °C avec une prévision de 48 h, 1,22 °C
  avec une prévision de 24 h. Le marché est nettement plus précis : il utilise des informations que les modèles mondiaux gratuits
  n'ont pas (modèles locaux à haute résolution, observations récentes, connaissance de l'aéroport).
- Quand le modèle s'écarte du prix de plus de 5 c, c'est lui qui a tort (biais de sélection) : il paie 0,45 pour une chance de 0,40.
- Le biais moyen du modèle (+0,55 °C, prévision trop froide) est réel mais petit devant l'écart d'information.

## Limites
- Pas de carnet : le prix d'achat est supposé. Le signe ne dépend pas de cette hypothèse (-3,0 c même à spread 0).
- Prévisions déterministes, pas d'ensemble. Une saison seulement (hiver boréal), 51 jours.
- Ce résultat ne dit rien d'une information que nous n'avons pas (observations en direct de la journée, modèles locaux).
  Le test en temps réel (`regle_meteo_2026-12-15.md`, ensemble de 82 membres) continue comme confirmation indépendante.

Prévisions : Open-Meteo (https://open-meteo.com), licence CC BY 4.0.

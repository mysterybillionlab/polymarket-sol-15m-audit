# Résultat : le favori SOL 15m sur l'historique d'avant la semaine de réglage

Calculé le 15/12/2026 avec la règle figée `regle_favori_historique_2026-12-15.md`. Lecture seule, aucun ordre réel.
Détail : `results/favori_historique_20261215_162318.csv`.

## Verdict : non confirmé hors échantillon, piste abandonnée
Sur 844 trades (créneaux du 01/10 au 06/12/2026, bande 0,65-0,92, prix à 14 min 00 s reconstruit à partir des échanges),
la règle gagne +1,1 c par share avec 2 c de spread, borne basse de l'intervalle à 95 % : -1,25 c. Le critère (borne basse > 0)
n'est pas rempli.

## Chiffres
| Spread supposé | Gain par share | Borne basse |
|---|---|---|
| 0,00 | +3,1 c | +0,75 c |
| 0,01 | +2,1 c | -0,25 c |
| **0,02 (décisif)** | **+1,1 c (±1,2)** | **-1,25 c** |
| 0,03 | +0,1 c | -2,25 c |
| 0,04 | -0,9 c | -3,25 c |

- Prix moyen payé 0,833 (hors spread), fréquence de gain 0,846.
- Par mois, à 2 c : octobre -1,5 c (n=358), novembre +3,1 c (n=432), 1-6 décembre +2,9 c (n=54). Instable.
- Même mesure sur la semaine de réglage (07-13/12, en échantillon) : +7,8 c (n=86). La reconstruction à partir des échanges colle
  aux prix à la minute (corrélation 0,997, même côté favori dans 98,4 % des créneaux, +9,5 c avec l'ancienne mesure).
  L'écart entre +7,8 c en échantillon et +1,1 c hors échantillon est le biais de sélection de la bande.

## À ne pas confondre
Une variante descriptive (prix moyen pondéré des 60 dernières secondes au lieu du dernier échange) donne +4,6 c, borne basse
+2,9 c, sur 1 320 trades. Elle n'a pas été retenue : ce prix a en moyenne 30 s de retard. Si le favori se renforce vers la fin,
on le « paie » trop peu cher dans le calcul. Elle sert seulement à montrer que le résultat dépend de la façon de mesurer le prix,
signe d'un avantage fragile. Ce n'est pas un résultat de la règle figée.

## Portée pratique
Même au mieux (+3 c à spread 0), la profondeur observée de 30 à 110 shares au meilleur niveau et environ 13 trades par jour
donnent quelques dollars à une vingtaine de dollars par jour. À +1 c, de l'ordre de 5 à 10 $ par jour.

## Limites
Dernier échange et non carnet ; frais 0,01 x p x (1 - p) non vérifiés pour octobre ; deux mois et un seul actif ; octobre a
moins d'échanges près de la fin (créneaux écartés : 10 % sans échange dans les 90 s).
Le test en direct de `CLAUDE.md` continue (même enregistreur que les autres tests), mais il ne décide plus rien.

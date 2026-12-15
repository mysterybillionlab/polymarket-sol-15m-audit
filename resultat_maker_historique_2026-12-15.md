# Résultat : favori en maker à 14 min, sur l'historique des échanges (01/10 au 06/12/2026)

Calculé le 15/12/2026 avec la règle figée `regle_maker_historique_2026-12-15.md` (script `historique_maker_arbitrage.py maker`).
Lecture seule, aucun ordre réel. Détail : `results/maker_historique_20261215_170834.csv`.

## Verdict : piste abandonnée (la règle dit « insuffisant », le signe est pourtant net)
Sur 6 423 créneaux, 315 ordres retenus (bande 0,65-0,92), 145 exécutés (46 %). Le seuil de la règle est 150 exécutions : on en a 145,
la règle dit donc « insuffisant ». Mais le résultat n'est pas ambigu :

| Groupe | n | Gain par share | Borne basse |
|---|---|---|---|
| Exécutés, frais 0,01 (décisif) | 145 | **-14,4 c** (±3,9) | **-22,1 c** |
| Exécutés, frais 0,07 (stress) | 145 | -15,3 c | -23,0 c |
| Exécutés, ordre un cent sous le bid | 137 | -15,0 c | -22,9 c |
| NON exécutés (gain qu'ils auraient eu) | 170 | **+17,0 c** | +15,3 c |

- Par mois (exécutés) : octobre -14,3 c (n=63), novembre -18,2 c (n=66), 1-6 décembre +0,8 c (n=16, trop peu). Les deux moitiés sont négatives.
- Les ordres exécutés gagnent 66 % du temps pour un prix de 0,805 ; les non exécutés gagnent 99,4 %. C'est la sélection adverse : un ordre
  passif au bid n'est servi que quand le prix du favori est en train de s'effondrer, donc quand il va souvent perdre. Quand le
  favori reste solide, personne ne vend au bid et l'ordre ne passe pas.

## Limites (à lire avant de citer ce résultat)
- Le carnet est reconstruit à partir d'échanges, pas observé. Contrôle sur le carnet réel enregistré (20 créneaux comparés sur 109, les
  autres sans enregistrement ou non reconstruits) : mid corrélé à 0,997, même côté favori 100 %, mais bid et ask ne sont à moins d'un
  cent du vrai que dans 50 à 55 % des cas, et le spread reconstruit (2,4 c) est plus large que le vrai (1,45 c).
- Le critère d'exécution « l'ask descend à b » n'est pas observable : les exécutions sont sous-estimées (145 au lieu de peut-être 200).
- Pas de file d'attente : un ordre au prix du bid exact n'est jamais exécuté dans ce test.
- Les frais maker réels sont inconnus. Le marché indique `takerOnly: true` avec une remise de 20 %, donc probablement 0 pour le maker :
  cela améliorerait le gain d'environ 0,2 c, rien de significatif.
- Le test en direct (carnet réel, même règle) continue ; il décide à 150 exécutions, et rien dans ce résultat ne le contredit.

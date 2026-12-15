# Résultat : arbitrage 5 min / 15 min sur SOL, sur l'historique des échanges (01/10 au 06/12/2026)

Calculé le 15/12/2026 avec la règle figée `regle_arbitrage_historique_2026-12-15.md` (script `historique_maker_arbitrage.py arbitrage`).
Lecture seule, aucun ordre réel. Détail : `results/arbitrage_historique_20261215_170838.csv`.

## Verdict selon la règle : « piste candidate », mais utilité pratique quasi nulle
- 6 423 créneaux observés, 1 333 exclus (strikes à moins de 5 pb), 3 937 avec une paire d'échanges des deux jambes à 1 seconde près,
  **34 occasions** (coût < 1 $ frais compris), soit environ une tous les deux jours.
- Gain par paire : **+0,44 $** (±0,09), borne basse de l'IC95 **+0,27 $**. Paiements 0 / 1 / 2 : 0 / 24 / 10 (jamais 0).
  Octobre +0,39 $ (17), novembre +0,71 $ (9), 1-6 décembre +0,24 $ (8) : positif tous les mois.
- La règle (au moins 30 occasions, borne basse > 0) est donc satisfaite.

## Pourquoi ce n'est pas une piste exploitable
1. **Montant** : avec la taille réellement échangée sur les deux jambes (le minimum des deux, entre 5 et 73 shares), le gain total
   est de **+102,7 $ en 67 jours, soit environ 1,5 $ par jour**, et seulement si chaque occasion avait été prise intégralement.
2. **Hétérogénéité** : 14 occasions coûtent 0,93 à 0,99 $ (gain de 1 à 7 c, marginal), 20 coûtent moins de 0,93 $, dont quatre entre
   0,36 et 0,58 $. Un marché liquide ne laisse pas de tels écarts : ce sont des échanges isolés sur des carnets minces.
3. **Pas des strikes mal ordonnés** : pour 31 occasions on connaît le prix des deux marchés dans la minute précédente ; 28 sont
   cohérentes avec l'ordre des strikes calculé (le Haut du marché au strike le plus bas valait plus). Les prix ont donc surtout
   bougé vite entre le dernier échange connu et l'occasion, et l'une des deux jambes a été exécutée à un prix « en avance »
   sur l'autre. Cela ressemble à du retard de mise à jour entre deux marchés qui bougent, pas à une erreur d'estimation de K.
4. **Risque d'exécution non simulé** : le test exige que les deux échanges aient eu lieu à une seconde d'écart, mais rien ne dit
   qu'on aurait obtenu les deux prix. Si une seule jambe passe, on garde un pari directionnel à 5 à 90 c. Le gain est donc surestimé.
5. Strikes Binance et non Chainlink, SOL seulement, frais 0,01 supposés pour les deux marchés.

## Suite
Le test en direct (`arb_5m15m.py`, carnets réels de SOL, BTC et ETH, contrôle 500 ms plus tard et taille d'au moins 5 shares sur
les deux jambes) est la vraie mesure. Il rend son verdict vers le 21/12/2026. Ce résultat historique dit seulement que les
occasions existent, qu'elles sont rares et petites ; il n'est pas à citer comme un gain exploitable.

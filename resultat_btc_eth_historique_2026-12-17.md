# Résultat : les trois règles rejouées sur BTC et ETH (01/10 - 06/12/2026)

Règle figée AVANT tout calcul : `regle_btc_eth_historique_2026-12-16.md`. Script : `replication_btc_eth_historique.py`
(`download` puis `analyze`). Détail chiffré : `results/btc_eth_historique_20261217_015533.csv`.
Même méthode que pour SOL (`resultat_favori_historique_2026-12-15.md`, `resultat_maker_historique_2026-12-15.md`,
`resultat_arbitrage_historique_2026-12-15.md`), mais les frais sont lus marché par marché dans le `feeSchedule` de Gamma.
Aucune ligne de ce rapport n'est un ordre réel : tout est rejoué sur des échanges passés.

## Résumé

| Règle | Actif | n | Gain par share | Borne basse IC 95 % | Verdict selon la règle |
|---|---|---|---|---|---|
| Favori (spread 2 c) | BTC | 878 | -1,20 c (± 1,28) | -3,72 c | non confirmé : abandon |
| Favori (spread 2 c) | ETH | 849 | +0,16 c (± 1,25) | -2,34 c | non confirmé : abandon |
| Maker au bid (exécutés) | BTC | 237 sur 387 ordres | -10,5 c (± 2,9) | -16,5 c | non confirmé : abandon |
| Maker au bid (exécutés) | ETH | 237 sur 398 ordres | -4,7 c (± 2,8) | -10,2 c | non confirmé : abandon |
| Arbitrage 5m/15m | BTC | 84 occasions | +0,263 $ par paire (± 0,046) | +0,177 $ | CANDIDATE PROVISOIRE |
| Arbitrage 5m/15m | ETH | 46 occasions | +0,277 $ par paire (± 0,064) | +0,156 $ | CANDIDATE PROVISOIRE |

Pour mémoire, SOL : favori +1,1 c (borne basse -1,25 c), maker -14,4 c (borne basse -22 c), arbitrage 34 occasions +0,44 $ (borne basse +0,27 $).

**Lecture honnête.** Le favori et le maker ne marchent sur aucun des trois actifs (six tests négatifs sur six). L'arbitrage sort
« candidat provisoire » sur les trois actifs, mais le contrôle sur les vrais carnets (section plus bas) montre que ce gain est
très probablement surestimé : voir « Contrôle avec les vrais carnets ».

## Données et erreurs (rien n'est avalé)

- Créneaux 15m valides : BTC 6 423 et ETH 6 423 sur 6 432 (9 créneaux absents de Gamma, les mêmes dates pour les deux). Marchés 5m : 6 423 pour chaque actif.
- Un échange dans les 90 s avant 14 min : BTC 97 % des créneaux, ETH 94 %.
- Frais BTC : taux 0,01 sur 4 856 marchés, 0,05 sur 1 567 (décembre). ETH : 0,01 partout. Exposant 1.
- Téléchargement : 280 erreurs DNS et 8 délais dépassés (le PC a perdu le réseau par moments), toutes rattrapées par les nouvelles tentatives
  (aucun « abandon » dans le compteur). Le téléchargement a duré 9 h au lieu d'1 h à cause de ces coupures.
- Limite de 6 000 échanges par marché (6 pages) atteinte pour 37 marchés BTC 15m et 3 marchés BTC 5m. L'API renvoie les plus récents d'abord :
  la fin du créneau est complète, il manque seulement le début de la fenêtre dans 6 marchés 15m et 3 marchés 5m. Effet : quelques occasions
  en moins, jamais en plus. ETH n'est jamais touché (maximum 1 563 échanges).
- Non testé : le carnet reconstruit du maker n'a pas pu être comparé au vrai carnet pour BTC et ETH (l'enregistreur v4 ne couvre que SOL).
  Pour SOL cette reconstruction était grossière (bid/ask à 1 c près dans environ 50 % des cas).

## Favori taker (bande 0,65-0,92 choisie sur SOL, donc hors échantillon pour BTC et ETH)

| Spread | BTC gain | BTC borne basse | ETH gain | ETH borne basse |
|---|---|---|---|---|
| 0,00 | +0,80 c | -1,72 c | +2,16 c | -0,34 c |
| 0,01 | -0,20 c | -2,72 c | +1,16 c | -1,34 c |
| **0,02 (décisif)** | **-1,20 c** | **-3,72 c** | **+0,16 c** | **-2,34 c** |
| 0,03 | -2,20 c | -4,72 c | -0,84 c | -3,34 c |
| 0,04 | -3,20 c | -5,72 c | -1,84 c | -4,34 c |

Par mois à 2 c : BTC octobre -0,4 c (n=408), novembre -1,8 c (n=403), 1-6 décembre -2,7 c (n=67) ; ETH octobre +3,4 c (n=375),
novembre -2,6 c (n=407), 1-6 décembre -0,9 c (n=67). Même à spread 0 la borne basse reste négative. Le seul résultat positif en échantillon sur SOL
(+10,6 c, une semaine) ne se retrouve ni sur BTC ni sur ETH.

## Maker au bid (carnet reconstruit à partir des échanges)

- BTC : 387 ordres retenus, 237 exécutés (61 %) : -10,5 c, borne basse -16,5 c. Les ordres NON exécutés auraient gagné +15,8 c (99,3 % de réussite).
  Frais 0,07 : -11,3 c ; bid - 1 c : -12,9 c. Octobre -10,6 c (n=95), novembre -7,8 c (n=124), 1-6 décembre -29,4 c (n=18).
- ETH : 398 ordres retenus, 237 exécutés (60 %) : -4,7 c, borne basse -10,2 c. Non exécutés +16,6 c (99,4 %). Frais 0,07 : -5,6 c ; bid - 1 c : -4,1 c.
  Octobre +3,4 c (n=107), novembre -10,6 c (n=115), 1-6 décembre -16,5 c (n=15).
- Même sélection adverse que sur SOL : on est exécuté quand le favori vient de se retourner contre nous, et on rate les ordres qui auraient gagné.
- Seuil de la règle (150 exécutions) atteint pour les deux actifs.

## Arbitrage 5m/15m (une paire par créneau, première occasion)

- BTC : 6 423 créneaux observés, 2 098 exclus (écart de strike < 5 points de base), 4 308 retenus, 84 occasions. Paiements 0/1/2 : 0/67/17.
  +0,263 $ par paire, borne basse +0,177 $. Octobre +0,27 $ (28), novembre +0,30 $ (37), 1-6 décembre +0,19 $ (19) ; deux moitiés +9,5 $ / +12,5 $.
  Avec la taille des échanges : +256 $ sur 67 jours, soit 3,8 $/jour au mieux.
- ETH : 1 653 exclus, 4 547 retenus, 46 occasions. Paiements 0/38/8. +0,277 $ par paire, borne basse +0,156 $. Octobre +0,32 $ (11),
  novembre +0,33 $ (23), 1-6 décembre +0,14 $ (12). Avec les tailles : +84 $ soit 1,3 $/jour au mieux.
- Total des trois actifs avec tailles : environ +443 $ en 67 jours, soit 6,6 $/jour au mieux, jambes non simulées.
- Aucun paiement à 0 sur les 164 occasions (SOL, BTC, ETH) : l'ordre des strikes déduit de Binance est cohérent avec les résultats officiels.
- Les six tests de cette étude (trois règles x deux actifs) : une « candidate » ne vaut donc que provisoirement (règle figée du 16/12).

### Contrôle de délai (exploratoire, hors règle figée : `extra_arbitrage_delai_2026-12-17.py`)

On exige que la deuxième preuve de prix arrive d à d+1 seconde après la première. Gain par paire :

| Délai | SOL | BTC | ETH |
|---|---|---|---|
| 0-1 s (test principal) | +0,44 $ (n=34) | +0,26 $ (n=84) | +0,28 $ (n=46) |
| 2-3 s | +0,30 $ (n=54) | +0,29 $ (n=135) | +0,29 $ (n=72) |
| 5-6 s | +0,27 $ (n=72) | +0,29 $ (n=190) | +0,28 $ (n=116) |

(Une première exécution, `results/extra_arbitrage_delai_20261217_015939.csv`, retenait la paire la moins chère du créneau au lieu de la première, comme le test principal ; elle est remplacée par `..._020435.csv`, qui reproduit exactement le test principal à d = 0.)

Le gain ne s'effondre pas avec le délai : dans les échanges, ces prix bas ne sont pas fugaces. Cela ne prouve pas qu'on pouvait les prendre :
un échange passé est du carnet DÉJÀ consommé par quelqu'un d'autre.

## Contrôle avec les vrais carnets (test en direct, vue intermédiaire, ne décide rien)

`arb_5m15m.py analyze` sur les carnets réels enregistrés du 14/12 au 17/12 (SOL, BTC, ETH ; environ 2,5 jours utiles car l'enregistreur
est resté arrêté environ 12 h le 16/12) :

- 447 créneaux observés, 382 retenus. Occasions exécutables avec le délai entre jambes de la règle : **3** seulement, soit 0,8 % des créneaux retenus
  (historique : 0,9 % SOL, 1,9 % BTC, 1,0 % ETH : fréquence du même ordre).
- Gain : **+0,006 $ par paire** (IC 95 % [+0,0002 ; +0,015]), +3,06 $ au total, contre +0,26 à +0,44 $ par paire dans l'historique.
- Coût minimal par créneau (frais compris) : p1 1,000, p10 1,029, médiane 1,215, comparable à l'historique BTC (0,942 / 1,019 / 1,192) et ETH (1,000 / 1,051 / 1,252).

Interprétation prudente : les occasions existent à peu près aussi souvent, mais dans les vrais carnets elles ne valent qu'environ 0,5 c, pas 26 à 44 c.
L'historique reconstruit à partir des échanges surestime donc très probablement le gain, parce qu'un échange montre un prix qui a été pris,
pas un prix que l'on pouvait encore prendre. Avec seulement 3 occasions, ce n'est PAS un verdict : la règle du test en direct (`regle_arbitrage_5m_15m_2026-12-14.md`)
demande 7 jours et au moins 30 occasions exécutables. Au rythme actuel (environ 1,2 occasion par jour) ce seuil serait atteint vers le 10/01/2027
et non vers le 21/12 ; à environ 1 $ par paire, l'enjeu serait d'ordre 1 $/jour.

## Conclusion

1. Favori taker et maker au bid : abandonnés sur SOL, BTC et ETH (borne basse négative partout, sélection adverse nette pour le maker).
2. Arbitrage 5m/15m : « candidate provisoire » sur le papier (trois actifs, trois mois, deux moitiés positives), mais le premier regard sur les vrais carnets
   donne un gain 40 à 70 fois plus petit (sur 3 cas seulement). Statut : à ne pas considérer comme un edge ; le test en direct tranchera, pas l'historique.
3. « Non démontré » ne veut pas dire « inexistant » : 67 jours, trois règles testées sur trois actifs (plus la météo), aucun edge net de coûts à ce jour.

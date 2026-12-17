# Y a-t-il un edge sur les marchés Polymarket « SOL Up/Down » ?

*English summary: a pre-registered, paper-only audit of Polymarket's 15-minute (and 5-minute) SOL "Up/Down" markets
against Binance prices. Fees and spread are accounted for, rules are frozen in files before computing, and no tradable
edge has been confirmed so far. Some tests are still running.*

**Réponse au 15/12/2026 : aucun avantage exploitable n'a été démontré.** Plusieurs tests sont encore en cours.
Aucun ordre réel n'a été passé. Ce dépôt n'est pas un conseil d'investissement.

![Gain moyen par pari des pistes testées : aucune n'est confirmée](resultats.svg)

Ce qu'il faut en retenir : trois pistes semblaient gagnantes à la première mesure. Aucune n'a tenu à la vérification.
La troisième passait même sa période de confirmation : le biais était dans la construction de l'échantillon
([détail](resultat_calibration_2026-12-15.md)).

## La question

Toutes les 15 minutes, Polymarket ouvre un marché : le prix de SOL finira-t-il au-dessus ou en dessous de son prix de
départ ? Le règlement se fait sur une moyenne de 60 secondes (flux Chainlink). Peut-on, avec les données publiques,
acheter à un prix inférieur à la vraie probabilité ?

## Méthode

- La règle de chaque test est écrite avant le calcul (fichiers `regle_*.md`). Elle précise la mesure et le seuil.
- Pas de look-ahead : une décision prise à l'instant t n'utilise que des données antérieures à t.
- Une piste n'est retenue que si la borne basse de son intervalle de confiance à 95 % reste au-dessus de zéro.
- Les frais (`taux × p × (1-p)`, payés par les takers) et, selon le test, le spread sont déduits.
- Un résultat positif est revérifié sur une période qui n'a jamais servi.

Limite à connaître : les règles des tests terminés ont été écrites et exécutées le même jour, avant la création de ce
dépôt. Leur antériorité ne peut donc pas être vérifiée par l'historique git.

## Résultats

`c` = cent par share. Les crochets donnent l'intervalle de confiance à 95 %.

| Test | Résultat | Conclusion |
|---|---|---|
| Binance (moyenne 60 s) prédit-il la résolution officielle ? | 662/672 (98,5 %) | oui, presque toujours |
| Acheter le favori à 14 min, semaine de réglage | n=84, +10,5 c [+3,8 ; +16,2] | biaisé : les seuils ont été choisis sur ces données |
| Même règle sur BTC et ETH (2 c de spread) | n=166, -5,5 c [-12,1 ; +0,8] | pas répliqué |
| Même règle sur SOL, 67 jours avant la semaine de réglage (prix à 14 min reconstruit à partir des échanges) | n=844, +1,1 c, borne basse -1,3 c | non confirmé : piste abandonnée ([détail](resultat_favori_historique_2026-12-15.md)) |
| Prévisions météo publiques contre prix des marchés « température maximale » (1 147 paris sur la période de confirmation d'un backtest de 51 jours) | -5,0 c, borne basse -7,7 c | perdant : abandon ([détail](resultat_meteo_backtest_2026-12-15.md)) |
| Favori en ordre passif (maker) à 14 min, carnet reconstruit à partir des échanges (67 jours) | 145 exécutions, -14,4 c, borne basse -22 c | perdant (sélection adverse) : abandon ([détail](resultat_maker_historique_2026-12-15.md)) |
| Arbitrage entre marchés 5 min et 15 min SOL, prix d'échanges réels (67 jours) | 34 occasions, +0,44 $ par paire, borne basse +0,27 $ | critère rempli mais environ 1,5 $ par jour au mieux et jambes non simulées : en attente du test en direct ([détail](resultat_arbitrage_historique_2026-12-15.md)) |
| Favori à 14 min sur BTC et ETH, 67 jours d'échanges reconstruits (2 c de spread) | BTC n=878, -1,2 c, borne basse -3,7 c ; ETH n=849, +0,2 c, borne basse -2,3 c | non confirmé : abandon ([détail](resultat_btc_eth_historique_2026-12-17.md)) |
| Ordre maker au bid sur BTC et ETH, 67 jours (carnet reconstruit à partir des échanges) | BTC 237 exécutions, -10,5 c, borne basse -16,5 c ; ETH 237 exécutions, -4,7 c, borne basse -10,2 c | perdant (sélection adverse) : abandon ([détail](resultat_btc_eth_historique_2026-12-17.md)) |
| Arbitrage entre marchés 5 min et 15 min sur BTC et ETH, prix d'échanges réels (67 jours) | BTC 84 occasions, +0,26 $ par paire, borne basse +0,18 $ ; ETH 46, +0,28 $, borne basse +0,16 $ | critère rempli sur le papier, mais un premier regard sur les vrais carnets en direct (3 occasions, +0,006 $ par paire) est bien plus bas : les prix des échanges avaient déjà été pris. En attente du test en direct ([détail](resultat_btc_eth_historique_2026-12-17.md)) |
| Délai de réaction de Polymarket à un saut Binance | médiane 86 ms (61 sauts) | trop court pour être exploité depuis un PC |
| Meilleurs portefeuilles sur 4 jours, suivis 3 jours | 5 sur 10 encore gagnants | pas démontré |
| Types de stratégie, hors échantillon | aucun type avec un intervalle au-dessus de 0 | pas démontré |
| Makers contre takers (7 jours) | makers +262 $/jour [-596 ; +1128] | pas démontré |
| Makers achetant entre 0,20 et 0,40, semaine précédente | +310 $/jour [-517 ; +1172] | non confirmé |
| Top 20 d'une semaine, mesuré la semaine suivante | +10 224 $ puis +3 445 $ [-114 ; +7 135] | pas démontré, de peu |
| Parier contre le créneau précédent | n=1159, +0,4 c [-2,5 ; +3,3] | non |
| Stratégie « les deux côtés » lue sur X | +0,9 c par créneau [-0,2 ; +2,1] | non |
| Maker à 0,90-0,95 dans la dernière minute | +4,0 c [+0,7 ; +7,2], puis +2,1 c [-2,7 ; +7,0] sur une semaine neuve | non confirmé |
| Acheter à 95 c ou à 5 c, SOL 15 min (3 semaines) | aucune des 12 cases retenue | non |
| Acheter à 95 c ou à 5 c, SOL 5 min (7 jours) | aucune des 10 cases retenue | non |
| Calibration par catégorie : côtés à 0,10-0,30 la veille (2 cases sur 57) | +3,2 c, et +7,9 c en météo, sur la période de confirmation | artefact : le filtre utilisait le volume final ; sans lui, prix 0,200 et fréquence de gain 0,200 |

Observations annexes :

- Sur 90 jours de prix Binance, le ratio de variance à 15 minutes (1 = marche aléatoire) vaut 0,92 [0,88 ; 0,97] pour
  SOL, 0,91 [0,84 ; 0,97] pour ETH et 0,97 [0,91 ; 1,03] pour BTC. À 5 minutes, il est compatible avec 1.
- Le portefeuille taker le plus performant semble réagir à Binance en moins de 500 ms avant ses trades (34 trades
  seulement : descriptif, et le portefeuille a été choisi après coup).

## Tests en cours

| Test | Condition pour conclure | Règle |
|---|---|---|
| Favori à 14 min, hors échantillon (créneaux après le 14/12/2026 03:00 UTC) | 450 trades (150 au départ, relevé le 15/12/2026 à 12 trades observés) ; borne basse > 0 avec 2 c de spread | voir ci-dessous. Le test historique du 15/12 est négatif : ce test en direct ne décide plus rien |
| Favori en ordre maker | 150 ordres virtuels exécutés | `regle_maker_2026-12-14.md` |
| Arbitrage entre les marchés 5 min et 15 min | 7 jours de collecte, au moins 30 occasions exécutables | `regle_arbitrage_5m_15m_2026-12-14.md` |
| Côtés à 0,10-0,30 la veille, en temps réel, avec le volume et le prix vendeur connus au moment du pari | 900 paris résolus (250 en météo) sur au moins 7 jours ; borne basse > 0 | `regle_calibration_temps_reel_2026-12-15.md` |
| Les récompenses de liquidité paient-elles plus que les pertes ? (simulation, 120 marchés) | 5 jours complets d'enregistrement | `regle_recompenses_2026-12-15.md` |
| Prévisions météo d'ensemble publiques contre marchés « température maximale », en temps réel (paramètres ajustés une seule fois, à partir du 21/12/2026) | 250 paris sur au moins 8 dates ; borne basse > 0 et les deux moitiés positives | `regle_meteo_2026-12-15.md` |

Les règles de calibration historique et des récompenses ont été publiées avant tout calcul de résultat. Celle du test
en temps réel a été écrite avant toute observation.

Règle du test principal, fixée d'avance : acheter le côté favori à t = 14 min si son prix est dans [0,65 ; 0,92], frais
`0,01 × p × (1-p)`. La piste est abandonnée si, à environ 450 trades, la borne basse de l'IC95 avec 2 c de spread ne
reste pas au-dessus de 0. Le seuil était de 150 trades à l'origine. Il a été relevé le 15/12/2026, alors que 12 trades
hors échantillon seulement étaient observés : 150 trades ne détectent qu'un gain net d'environ 5 c, 450 à partir de 3-4 c.

## Non testé

Portefeuilles sur BTC, marchés d'une heure, signal tiré des futures Binance, couvertures en dehors de Polymarket.

## Reproduire

Python 3.12, `pip install -r requirements.txt`. Lancer les commandes depuis la racine du dépôt. Les données ne sont pas
incluses : les scripts les retéléchargent depuis les API publiques de Polymarket et de Binance. Les fenêtres sont
calculées par rapport à l'instant du lancement, les chiffres différeront donc de ceux ci-dessus. L'historique fin des
prix ne remonte qu'à environ 7 jours.

| Commande | Rôle |
|---|---|
| `python audit_sol.py` | audit 7 jours et test du favori |
| `python replication_btc_eth.py` | réplication sur BTC et ETH |
| `python archive_prices.py` puis `python calibration.py` | calibration du prix du marché |
| `python recorder_v4.py` | enregistre le carnet en direct |
| `python latency_probe.py --hours 1.5` | délai de réaction à Binance |
| `python arb_5m15m.py record` puis `python arb_5m15m.py analyze` | arbitrage 5 min / 15 min |
| `python wallets_study.py`, `python wallets_profile.py` | gains et profils des portefeuilles |
| `python wallets_oos.py`, puis `python maker_prev_week.py` et `python recettes_semaine3.py` | télécharge trois semaines d'exécutions et teste hors échantillon |
| `python maker_taker.py`, `python big_winners.py`, `python recettes_twitter.py`, `python reversal.py`, `python extremes.py 15m` | calculs locaux sur ces semaines |
| `python download_5m.py` | marchés 5 min (lance `extremes.py 5m`) |
| `python taker_signal.py`, `python taker_signal_ms.py` | le meilleur taker réagit-il à Binance ? |
| `python calibration_marches.py all` | calibration des prix par catégorie (long, reprend après une coupure) |
| `python calibration_diag_volume.py` | contrôle du biais lié au filtre de volume (après la commande précédente) |
| `python calibration_temps_reel.py record` puis `python calibration_temps_reel.py analyze` | le même pari, en temps réel |
| `python favori_historique.py download` puis `python favori_historique.py analyze` | favori SOL 15m sur l'historique des échanges |
| `python replication_btc_eth_historique.py download` puis `... analyze` | les trois règles rejouées sur BTC et ETH (frais lus marché par marché) |
| `python extra_arbitrage_delai_2026-12-17.py` | exploratoire : l'arbitrage survit-il à un délai entre les deux jambes ? |
| `python historique_maker_arbitrage.py download`, puis `... maker` et `... arbitrage` | maker et arbitrage 5 min / 15 min sur l'historique des échanges (carnet reconstruit à partir des échanges) |
| `python meteo_backtest.py download` puis `python meteo_backtest.py analyze` | météo : prévisions passées contre prix passés |
| `python meteo_temps_reel.py record` (puis `fit` à partir du 21/12, puis `analyze`) | météo : le même test en temps réel (prévisions Open-Meteo, CC BY 4.0) |
| `python recorder_recompenses.py` | enregistre les carnets des marchés récompensés (script d'analyse à venir) |

Les adresses de portefeuilles sont remplacées par une empreinte dans les fichiers écrits. C'est une pseudonymisation,
pas un anonymat : les données d'origine sont publiques sur la blockchain.

Défaut connu : `reversal.py` retient le prix le moins cher d'une même seconde, ce qui favorise la stratégie testée. La
conclusion (pas d'avantage) n'en est pas modifiée.

## Crédits

Étude menée avec l'aide de Claude Code (assistant IA) pour le code et l'analyse.

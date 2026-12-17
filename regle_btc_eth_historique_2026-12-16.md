# Règle FIGÉE : les trois règles SOL rejouées sur BTC et ETH (01/10 au 06/12/2026)

Écrite le 16/12/2026 avant tout téléchargement et tout calcul de ce test. Lecture seule, aucun ordre réel. Seule la disponibilité des
marchés (`btc|eth-updown-15m-{ts}` et `-5m-`), des échanges et des frais a été vérifiée sur quelques jours.
Elle complète `regle_favori_historique_2026-12-15.md`, `regle_maker_historique_2026-12-15.md` et
`regle_arbitrage_historique_2026-12-15.md`, dont tout ce qui n'est pas modifié ci-dessous s'applique tel quel (mêmes fenêtres, mêmes
bornes, mêmes seuils, mêmes méthodes de reconstruction et de bootstrap).

## Ce qui change
- **Actifs** : BTC et ETH, chacun testé séparément (BTCUSDT et ETHUSDT chez Binance pour les strikes). Mêmes créneaux que SOL.
- **Frais** : lus pour chaque marché dans son `feeSchedule` Gamma (taux et exposant). Gain taker = gagné - prix - taux x (p x (1-p))^exposant.
  Ils ont changé en cours de période pour le BTC (0,01 en octobre-novembre, 0,05 en décembre sur les jours vérifiés) : on ne suppose rien.
  Arbitrage : frais de chaque jambe avec le taux de son marché. Maker : coefficient = taux du marché 15m (prudent : les makers ne paient
  probablement rien), stress 0,07.
- **Bande du favori** [0,65 ; 0,92] : choisie sur SOL, donc entièrement hors échantillon pour BTC et ETH.

## Trois règles x deux actifs = six tests
1. **Favori taker** : prix à 14 min 00 s = dernier échange de ]ts+750 ; ts+840], spread 0,02 décisif ; au moins 450 trades.
2. **Maker au bid du favori** : carnet reconstruit, ordre exécuté ou non selon la règle ; décision à 150 exécutions.
3. **Arbitrage 5m/15m** : paires d'échanges à 1 s près, au moins 5 shares par jambe, écart de strikes >= 5 pb, une paire par créneau ;
   décision à 30 occasions.

Dans chaque test : borne basse = la plus basse des bootstraps par créneau et par jour (3 000 tirages, graine 1) ; piste candidate seulement
si borne basse > 0 (favori : et les deux moitiés chronologiques positives), au moins le nombre d'observations indiqué ; sinon « non confirmé »
ou « insuffisant ».

## Précaution contre les comparaisons multiples
Six tests : une piste « candidate » ici serait **provisoire** (un résultat sur six peut sortir par hasard). Elle ne vaudrait que si elle
reste candidate sur ses deux moitiés et pour au moins un mois sur deux, puis serait confirmée sur des données nouvelles avant toute
conclusion. Un résultat négatif n'est pas à nuancer.

## Descriptif seulement (ne décide rien)
Spreads 0 / 0,01 / 0,03 / 0,04 pour le favori ; coefficient 0,07 et ordre à bid - 1 c pour le maker ; résultats par mois ; contrôle de
la reconstruction du carnet sur le carnet réel enregistré, s'il couvre BTC ou ETH (sinon non contrôlable, et c'est annoncé).

## Limites connues d'avance
Celles des trois règles d'origine (dernier échange n'est pas un carnet, carnet reconstruit grossier, deux jambes de l'arbitrage non simulées,
strikes Binance et non Chainlink), plus : les frais dépendent des marchés, et les marchés BTC ont plus d'échanges que SOL (le prix
retenu est donc plus frais qu'en SOL, ce qui n'est pas comparable à 100 %).

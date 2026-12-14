# Règle FIGÉE : parier contre le créneau précédent

Écrite le 14/12/2026 après avoir vu, sur 90 jours de Binance, que deux créneaux SOL 15m consécutifs vont dans le
même sens 48,3 % du temps, et AVANT de regarder les prix Polymarket à l'ouverture.

- Données : les 1 344 créneaux SOL de `data_wallets/` (deux semaines, incluses dans les 90 jours : pas un test
  hors échantillon de la direction, seulement du prix demandé par le marché).
- Trade : à l'ouverture, acheter l'issue opposée au gagnant du créneau précédent, au prix du premier achat taker
  réellement exécuté sur cette issue entre t+5 s et t+60 s. Frais 0,01*p*(1-p).
- Affiché : n, fréquence de gain, prix moyen payé, PnL/share, erreur-type, IC95.
- Candidat seulement si la borne basse de l'IC95 est > 0, et alors à confirmer sur des créneaux futurs.

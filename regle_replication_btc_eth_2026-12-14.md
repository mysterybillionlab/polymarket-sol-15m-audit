# Règle FIGÉE : réplication du biais favori sur BTC et ETH

Écrite le 14/12/2026 AVANT tout téléchargement de prix ou de résultat BTC/ETH.

## Données
Marchés `btc-updown-15m-{ts}` et `eth-updown-15m-{ts}`, mêmes 672 créneaux (7 jours) que le dernier audit SOL.
Prix `Up` à ts+840 (Data API v2, `as_of`, rejet si plus vieux que 120 s). Résultat officiel Gamma `closed=true`.

## Règle (identique à SOL, rien n'est réajusté)
Acheter le côté favori si son prix est dans [0,65 ; 0,92]. PnL/share = gain - prix - 0,01*p*(1-p) - spread.
Spread principal : 2 c (0 c et 1 c affichés aussi).

## Mesure
BTC, ETH, puis BTC+ETH réunis. n, prix moyen, taux de gain, PnL moyen, erreur-type, IC95 bootstrap
(3000 tirages, graine 1) rééchantillonné PAR CRÉNEAU, car BTC et ETH d'un même créneau sont corrélés.

## Lecture (sur BTC+ETH réunis, spread 2 c)
- Borne basse de l'IC95 > 0 : soutient la piste.
- PnL moyen <= 0 : le biais n'est pas général, mauvais signe pour SOL.
- Sinon : ne permet pas de conclure.

## Limites connues d'avance
- Même semaine que celle qui a servi à choisir la bande sur SOL : ce n'est pas un test hors échantillon dans le temps.
- Environ 170 trades attendus, soit une incertitude d'environ ±6 c : seuls les gros effets sont détectables.
- Cela ne modifie pas la règle SOL, qui reste la seule à décider.

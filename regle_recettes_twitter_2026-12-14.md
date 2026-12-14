# Règle FIGÉE : deux recettes lues sur X, testées sur SOL 15m

Écrite le 14/12/2026 avant tout calcul. Données : les 1 344 créneaux de `data_wallets/`.

A. "Les deux côtés" (bot gabagool22 décrit par @lorden_eth) : dès qu'un achat taker a lieu à 0,35 ou moins sur une
   issue, acheter 1 share de cette issue au prix du premier achat taker suivant (>= 1 s après). Puis acheter l'autre
   issue dès que (prix payé + prix d'un achat taker sur l'autre) <= 0,99, au prix du premier achat taker suivant
   (>= 1 s après). Une jambe jamais couverte est tenue jusqu'à l'échéance. Frais 0,01*p*(1-p). Une fois par créneau.
B. "Maker en fin de créneau" (@_dominatos) : exécutions maker des 10 dernières secondes (et, à part, des 60
   dernières) dont le prix ramené à un achat est entre 0,90 et 0,95, tenues jusqu'à l'échéance.

Affiché : n, PnL par share ou par créneau, erreur-type (groupée par créneau), IC95. Recette retenue seulement si la
borne basse est > 0, puis à confirmer sur des données futures. B mesure les makers en place, pas un nouvel arrivant.

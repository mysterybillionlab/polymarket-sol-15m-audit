# Règle FIGÉE : acheter à 95 c ou à 5 c, à différents moments (SOL 15m et 5m)

Écrite le 14/12/2026 avant le calcul. Taker (ce qu'un particulier peut réellement faire).

- Données : 15m = les 3 semaines de `data_wallets/` ; 5m = les 7 derniers jours (à télécharger, `data_5m/`).
- Déclencheur : premier achat taker réel à X ± 1 c (X = 0,95 ou 0,05) dans la fenêtre de temps restant.
- Exécution : premier achat taker suivant sur la même issue (>= 1 s après), médiane de la seconde, seulement s'il
  est à X + 2 c au plus (ordre limite). Un trade par créneau et par case. Frais du marché x p(1-p).
- Temps restant, 15m : 15-10 min, 10-5, 5-2, 2-1, 60-30 s, 30-5 s. 5m : 5-3 min, 3-2, 2-1, 60-30 s, 30-5 s.
- IC95 : intervalle de Wilson sur la fréquence de gain, moins le coût moyen.
- Une case n'est retenue QUE si la borne basse est > 0 dans CHACUNE des deux moitiés de la période. Sinon : rien.

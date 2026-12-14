# Règle FIGÉE : les makers gagnent-ils en achetant entre 0,20 et 0,40 ?

Écrite le 14/12/2026 après avoir vu cette case (l'une des 9 cases exploratoires de `maker_taker.py`) sur les 7 jours
les plus récents, et AVANT tout téléchargement d'exécutions de la semaine précédente.

- Données : SOL 15m, les 672 créneaux qui précèdent immédiatement la fenêtre déjà étudiée (aucun recouvrement).
- Mesure unique : gain des exécutions maker dont le prix ramené à un achat est dans [0,20 ; 0,40), tenues jusqu'à
  l'échéance, en $ par jour. IC95 par rééchantillonnage des créneaux (3000 tirages, graine 1).
- Confirmé seulement si la borne basse est > 0. Sinon : hasard, on abandonne.
- Affiché aussi, sans décision : le total des makers sur cette semaine.
- Même confirmé, ce serait le gain de TOUS les makers présents, pas celui qu'obtiendrait un nouvel arrivant placé
  au bout de la file d'attente.

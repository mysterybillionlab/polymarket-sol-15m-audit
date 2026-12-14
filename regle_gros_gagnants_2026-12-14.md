# Règle FIGÉE : les gros gagnants d'une semaine gagnent-ils la suivante ?

Écrite le 14/12/2026 avant tout croisement des portefeuilles entre les deux semaines.

- Données : `data_wallets/` (semaine A = 30/11-07/12, semaine B = 07/12-14/12, SOL 15m).
- Sélection : les 20 plus gros gains de la semaine A parmi les portefeuilles présents sur au moins 30 créneaux.
- Mesure en semaine B : gain total du groupe (IC95, rééchantillonnage des créneaux) et part de gagnants parmi les
  présents. "Gagnants persistants" seulement si la borne basse est > 0 ET au moins 60 % sont gagnants.
- Aussi : corrélation de rang A/B sur les portefeuilles présents sur au moins 30 créneaux les deux semaines.
- La description de leur méthode (maker/taker, paires, moment) porte sur ceux gagnants les deux semaines : ils sont
  choisis après coup, donc c'est descriptif et ne prouve rien.

# Règle FIGÉE : sur l'ensemble des trades, les makers gagnent-ils ?

Écrite le 14/12/2026 avant tout calcul du gain total par rôle (maker / taker).

- Données : exécutions SOL 15m sur 7 jours déjà téléchargées (`data_wallets/`).
- Gain d'une exécution tenue jusqu'à l'échéance : (paiement - prix) x taille à l'achat, l'inverse à la vente ;
  frais 0,01*p*(1-p) pour les takers. Contrôle : maker + taker = - frais.
- Question principale : gain total des makers, en $ par jour et en % du volume, IC95 par rééchantillonnage des
  créneaux (3000 tirages, graine 1). "Avantage maker" seulement si la borne basse est > 0.
- Question secondaire (observation vue après coup, à traiter comme exploratoire) : gain sur les 3 derniers jours des
  portefeuilles présents sur au moins 17 créneaux des 4 premiers, avec le même IC95.
- Détail par moment du créneau et par niveau de prix : exploratoire, aucune conclusion à en tirer seul.
- Si l'avantage maker est confirmé sur SOL, le vérifier sur BTC avant d'en tirer quoi que ce soit.

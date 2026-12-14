# Règle FIGÉE : qui gagne de l'argent sur SOL 15m ?

Écrite le 14/12/2026 avant tout calcul de gain par portefeuille (seuls le nombre de portefeuilles et le volume
d'un unique créneau avaient été regardés). Étude descriptive sur données publiques, portefeuilles anonymisés.

## Données
672 derniers créneaux SOL 15m (7 jours), toutes les exécutions makers et takers (`/v2/trades`, `taker_only=false`).

## Gain d'un portefeuille sur un créneau
Flux de trésorerie des achats/ventes + 1 $ par token gagnant détenu - frais taker (0,01*p*(1-p) par share).
Un solde de token négatif est supposé venir d'un "split" à 1 $ la paire. Contrôle : la somme des gains de tous
les portefeuilles doit valoir environ moins le total des frais.

## Sélection puis test
- Sélection : 384 premiers créneaux (4 jours). Parmi les portefeuilles présents sur au moins 30 créneaux,
  les 10 plus gros gains totaux.
- Test : 288 derniers créneaux (3 jours). Gain de ces 10 portefeuilles, et corrélation de rang (Spearman) des gains
  entre les deux périodes pour tous les portefeuilles présents sur au moins 30 créneaux puis au moins 20.
- "Il existe un savoir-faire" si au moins 7 des 10 restent gagnants ET la corrélation de rang est > 0,2.
- Un portefeuille gagnant ne prouve pas que sa stratégie est copiable (vitesse, capital, ordres maker).

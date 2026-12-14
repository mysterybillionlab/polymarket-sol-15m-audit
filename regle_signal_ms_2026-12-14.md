# Règle FIGÉE : réagit-il, ou anticipe-t-il ? (à la milliseconde)

Écrite le 14/12/2026 après le test à la seconde (pic de mouvement entre T-3 et T+1) et AVANT ce calcul.

- Données : trades du carnet enregistrés par `recorder_v4.py` (heure du moteur en ms), reliés aux exécutions
  data-api des mêmes créneaux pour retrouver le portefeuille ; prix SOLUSDT aggTrades Binance (ms).
- Mesure : mouvement de SOL dans le sens du pari avant (t-2000, t-500, t-200 ms) et après (t+200, t+500,
  t+2000 ms) l'exécution, pour lui et pour les autres takers.
- "Il réagit" si (lui - autres) sur [t-2000 ms, t] a une borne basse IC95 > 0 ; "il anticipe" si c'est le cas sur
  [t, t+2000 ms] et pas avant. Moins de 30 trades à lui : aucune conclusion.

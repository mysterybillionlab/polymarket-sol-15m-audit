# Règle FIGÉE : le meilleur taker réagit-il à Binance ?

Écrite le 14/12/2026 avant tout croisement de ses trades avec les prix Binance.

- Portefeuille : celui au plus gros gain sur 2 semaines parmi les "réguliers" (t > 3) de `big_winners.py`.
  Choisi après coup : ceci DÉCRIT sa méthode, ne prouve aucun edge.
- Horodatage data-api T : mesuré contre l'enregistreur, l'appariement a lieu entre T-2 s et T (219 trades).
  "Avant le trade" = prix Binance connus à T-3 s au plus tard.
- Mesure principale : mouvement de SOLUSDT dans le sens de son pari entre T-33 s et T-3 s, comparé à celui des
  autres takers sur les mêmes créneaux (IC95 de la différence, rééchantillonnage des créneaux, graine 1).
  "Il réagit à Binance" seulement si la borne basse est > 0.
- Secondaire (descriptif) : mêmes mouvements sur 10 s et 5 s avant, autour et 30 s après ; écart entre notre
  modèle TWAP (données jusqu'à T-3 s) et le prix qu'il paie, comparé aux autres takers.
- Une transaction compte une fois.

# Règle FIGÉE : arbitrage 5 min / 15 min sur SOL, sur l'historique des échanges (01/10 au 06/12/2026)

Écrite le 15/12/2026 avant tout calcul de ce test. Lecture seule, aucun ordre réel. Reprend `regle_arbitrage_5m_15m_2026-12-14.md`
(test en direct sur SOL, BTC et ETH, qui continue) avec des prix d'achat tirés d'échanges réels. SOL seulement (BTC et ETH : non testés ici).

## Principe (inchangé)
Le 15m (début ts) et le dernier 5m (début ts + 600) finissent à ts + 900 et se règlent sur le même TWAP 60 s. Avec K_bas <= K_haut
leurs prix de départ, acheter « Haut » sur le marché de K_bas et « Bas » sur celui de K_haut rapporte au moins 1 $ par paire.
K est estimé comme dans `arb_5m15m.py` : moyenne des 60 clôtures Binance SOLUSDT à 1 s avant ts (K15) et avant ts + 600 (K5).
Créneau retenu seulement si |K15 - K5| >= 5 points de base. Jambes : si K15 < K5, Haut du 15m et Bas du 5m ; sinon Haut du 5m et Bas du 15m.

## Prix d'achat observés (échanges `taker_only`, fenêtre ]ts + 602 s ; ts + 895 s])
Un échange est une preuve de prix d'achat d'un jeton : achat du jeton au prix x (coût x), ou vente du jeton opposé au prix y
(coût 1 - y). Chaque preuve doit porter sur au moins 5 shares (MIN_SIZE de la règle d'origine).
Une occasion = une preuve pour chaque jambe, à au plus 1 seconde l'une de l'autre, avec
coût = c1 + c2 + 0,01 x c1 x (1 - c1) + 0,01 x c2 x (1 - c2) < 1 (taux de frais 0,01 pour les deux marchés, comme la formule de
CLAUDE.md). Ce sont des prix réellement exécutés : le contrôle « 500 ms plus tard » de la règle d'origine est remplacé par
l'exigence que les deux échanges aient eu lieu. Une seule paire par créneau : la première dans le temps (le coût le plus bas à
égalité de seconde).

## Mesure
Créneaux observés, retenus (écart de K >= 5 pb), avec au moins une preuve de prix sur chaque jambe, avec occasion ; coût minimal
par créneau ; gain par paire = paiement - coût, avec les résultats officiels des deux marchés (Gamma, `outcomePrices`) ;
paires payant 0, 1 ou 2 (0 = ordre des K mal estimé) ; gain total.

## Décision (seuils d'origine)
- Moins de 30 occasions : abandon.
- Sinon, piste candidate seulement si la borne basse de l'IC95 du gain par paire (bootstrap par créneau et par jour UTC, 3 000
  tirages, graine 1, la plus basse des deux) est > 0.

## Limites connues d'avance
- Seuls les prix des échanges qui ont eu lieu sont visibles : des cotes qui n'ont pas été prises ne comptent pas (nombre d'occasions
  sous-estimé). À l'inverse, deux échanges distants d'une seconde supposent d'exécuter les deux jambes en moins d'une seconde
  et sans risque qu'une seule passe : gain surestimé.
- Strike Binance, pas Chainlink : l'ordre de K peut être faux quand l'écart est proche de 5 pb (visible dans les paires à 0).
- SOL seulement ; frais de 0,01 supposés pour les deux marchés.

# Règle FIGÉE : arbitrage entre marchés 5 minutes et 15 minutes

Écrite le 14/12/2026 AVANT toute collecte de carnets 5m/15m. Aucun ordre réel.

## Principe
Le 15m (début `ts`) et le dernier 5m (début `ts+600`) finissent à `ts+900` et se règlent sur le même TWAP 60 s
Chainlink. Avec K_bas <= K_haut leurs prix de départ, acheter "Up" sur K_bas et "Down" sur K_haut rapporte
toujours au moins 1 $ par paire (2 $ si le prix final tombe entre les deux).

## Données
`arb_5m15m.py record` : SOL, BTC, ETH, de `ts+600` à `ts+900`, meilleurs bid/ask et tailles des 4 tokens.
K estimé par le TWAP 60 s Binance avant `ts` et avant `ts+600` (connu au début de l'observation).

## Détection
- Créneau retenu seulement si |K15 - K5| >= 5 points de base du prix (les quasi-égalités sont exclues).
- Coût = ask1 + ask2 + frais, frais = taux du marché * p * (1-p) pour chaque jambe.
- Observation entre `ts+602` et `ts+895`, données Polymarket âgées de 2 s au plus.
- Occasion à l'instant t si coût < 1. Elle n'est "exécutable" que si, 500 ms plus tard, le coût est toujours
  < 1 et la taille disponible sur les DEUX jambes est d'au moins 5 shares. Le prix retenu est celui de t+500 ms.
- Au plus un achat par paire de marchés (la première occasion exécutable).

## Mesure
Créneaux observés et retenus, créneaux avec occasion brute, avec occasion exécutable, coût minimal par créneau,
gain réel avec les résultats officiels des deux marchés (gain - coût), nombre de paires ayant rapporté 0
(ordre des K mal estimé), 1 ou 2, gain total avec la taille disponible.

## Décision (après 7 jours de collecte, pas avant)
- Moins de 30 occasions exécutables : abandon.
- Sinon, candidat seulement si la borne basse de l'IC95 du gain par paire (rééchantillonnage par créneau) est > 0.
- Limite connue : les deux ordres ne sont pas simultanés ; la mesure ne simule pas le cas où une seule jambe passe.

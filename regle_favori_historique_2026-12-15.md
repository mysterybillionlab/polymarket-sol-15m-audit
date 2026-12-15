# Règle FIGÉE : test du favori SOL 15m sur l'historique d'avant la semaine de réglage

Écrite le 15/12/2026 avant tout calcul de ce test (seules la disponibilité des données et leur format ont été vérifiés).
Lecture seule, aucun ordre réel. Complète le test en direct de `CLAUDE.md`, qui continue.

## Pourquoi c'est un test hors échantillon valable
La bande de prix [0,65 ; 0,92] a été choisie sur la semaine du 7 au 14/12/2026. Tout créneau antérieur au 7/12 n'a pas servi à la
choisir. Les prix « à 14 min » (1 minute avant la fin) n'existent à la minute que sur 7 jours, mais les échanges individuels
(`data-api.polymarket.com/v2/trades`, `taker_only=true`) remontent à plusieurs mois : on en tire le prix à 14 min 00 s.
Le test de 38 jours fait auparavant utilisait un prix à environ 5 min de la fin, donc pas exactement cette règle.

## Données
- Créneaux `sol-updown-15m-{ts}`, ts multiple de 900 s. Test : du 01/10/2026 00:00 UTC au 06/12/2026 23:45 UTC.
  Validation seulement (hors test) : du 07/12/2026 au 13/12/2026, pour comparer cette reconstruction aux prix à la minute
  de `audit_sol_history.csv`.
- Résultat : `outcomePrices` de Gamma (une seule issue >= 0,99), issues dans l'ordre ["Up", "Down"], sinon créneau écarté et compté.
- Prix à 14 min 00 s : dernier échange (`timestamp` dans ]ts + 750 s ; ts + 840 s], c'est-à-dire dans les 90 s qui précèdent
  l'instant de décision). p_haut = prix si `outcome_index` = 0, sinon 1 - prix. Plusieurs échanges à la même seconde : moyenne
  pondérée par la taille. Aucun échange dans la fenêtre : créneau écarté et compté.

## Règle (identique au test en direct)
Favori = le côté dont le prix q = max(p_haut, 1 - p_haut) est dans [0,65 ; 0,92]. On l'achète.
Gain par share = gagné - q - 0,01 x q x (1 - q) - spread (formule d'`audit_sol.py`). Spread décisif : 0,02.

## Décision
- Gain moyen par share ; borne basse = la plus basse de deux bornes bootstrap à 95 % (3 000 tirages, graine 1), l'une en tirant
  les créneaux, l'autre en tirant les jours UTC.
- Piste CANDIDATE si borne basse > 0 ET gain total positif dans chacune des deux moitiés chronologiques, avec au moins 450 trades.
  Moins de 450 trades : « insuffisant ». Borne basse <= 0 avec au moins 450 trades : « non confirmé hors échantillon », la piste
  est abandonnée (le test en direct se poursuit sans enjeu).
- Descriptif seulement : spreads 0 / 0,01 / 0,03 / 0,04, prix moyen pondéré des 60 dernières secondes à la place du dernier
  échange, résultats par mois, comparaison avec les prix à la minute sur la semaine de validation.

## Limites connues d'avance
- Le dernier échange peut être au prix acheteur ou vendeur : le spread supposé de 0,02 est une approximation, pas un carnet.
- Moins d'échanges près de la fin en octobre qu'en décembre : plus de créneaux écartés, et ceux gardés sont les plus actifs
  (sélection faite avec des informations antérieures à la décision, donc sans fuite).
- Les frais 0,01 x p x (1 - p) viennent de l'utilisateur ; le champ `feeSchedule` les confirme pour décembre, pas pour octobre.
- Deux mois seulement, un seul actif.

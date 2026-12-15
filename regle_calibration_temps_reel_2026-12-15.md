# Règle FIGÉE : test en temps réel des deux cases de calibration

Écrite le 15/12/2026 avant toute observation en temps réel. Lecture seule, aucun ordre réel.
Suite de `regle_calibration_2026-12-15.md` : 2 cases sur 57 ont passé découverte et confirmation
(T-1j, prix 0,10-0,30, les deux côtés : « toutes catégories » et « Météo »). Ce ne sont que des pistes.

Soupçon principal : le filtre historique « volume total >= 10 000 $ » utilise le volume final, inconnu au moment du pari.

## Observation (tout est connu à l'instant T)
- Marchés ouverts (Gamma `/markets/keyset`, `closed=false`), hors slugs `updown` / `up-or-down`.
- R = `gameStartTime` s'il existe, sinon `endDate`, tels qu'affichés à T.
- Un relevé toutes les 30 min ; un marché est observé UNE fois, au premier relevé où R - maintenant est entre 23 h et 25 h.
  Marché créé au moins 1 jour avant T.
- Volume à T (champ courant) >= 1 000 $. Le sous-groupe >= 10 000 $ est affiché à titre descriptif, sans décision.
  (Modifié le 15/12 avant tout pari observé et tout résultat : la règle disait 10 000 $, mais seuls 284 marchés ouverts
  atteignaient ce volume, contre 1 296 à 1 000 $ ; l'essentiel du volume arrive près de la fin.)
- Carnet réel au moment du relevé : meilleur achat (bid) et meilleure vente (ask) de chaque côté.
- Pari : chaque côté dont le milieu (bid + ask) / 2 est dans [0,10 ; 0,30] et l'écart ask - bid <= 0,10.
  Prix payé = meilleur ask. Frais = taux du marché x (p x (1-p)) ^ exposant. Une share, gardée jusqu'à la résolution.
- Tous les côtés admissibles sont pris (pas de limite par événement) ; les relevés par événement restent groupés
  dans le calcul d'incertitude.

## Résolution
`outcomePrices` de Gamma une fois le marché clos (y compris 50/50). Toujours non résolu 7 jours après R : compté et signalé.

## Décision
- Borne basse = la plus basse entre l'IC95 bootstrap par événement (3000 tirages, graine 1) et Wilson (effectif =
  événements) moins le coût moyen.
- H1 « toutes » : on décide à partir de 900 paris résolus, 500 événements et 7 jours distincts.
- H2 « Météo » : on décide à partir de 250 paris résolus, 150 événements et 7 jours distincts.
- Piste candidate seulement si borne basse > 0 au moment de la décision ET gain total positif dans chacune des deux
  moitiés chronologiques. Sinon abandon.
- Au plus tard après 21 jours : on rapporte ce qu'on a ; borne basse <= 0 = « non démontré », abandon.
- Deux hypothèses, chacune à 95 % : environ 1 chance sur 10 qu'au moins une passe par hasard.
- Les chiffres intermédiaires peuvent être affichés, ils ne déclenchent aucune décision.

## Limites connues d'avance
- Un PC éteint fait manquer des marchés (absence au hasard vis-à-vis des résultats, mais moins de données).
- Une seule share au meilleur prix : on enregistre la taille affichée, l'impact d'une taille plus grande n'est pas testé.
- L'argent reste immobilisé environ 1 à 2 jours.

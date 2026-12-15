# Règle FIGÉE : backtest du test météo sur le passé (25/10 au 14/12/2026)

Écrite le 15/12/2026 avant tout calcul de résultat du backtest (seules la disponibilité des données et la structure des
marchés ont été vérifiées). Lecture seule, aucun ordre réel. Complète `regle_meteo_2026-12-15.md` (test en temps réel, qui
continue et sert de confirmation indépendante).

## Données
- Événements : marchés `highest-temperature-in-...` clos, de fin 12:00 UTC, jours D du 25/10/2026 au 14/12/2026. Mêmes exclusions
  que le test en temps réel (11 tranches qui recouvrent tous les entiers, station METAR connue dans `data_meteo/stations.json`).
  Station = celle de la `resolutionSource` de l'événement. Résultat = tranche dont `outcomePrices` OUI = 1 (une seule, sinon écarté).
- Prévision : Open-Meteo Previous Runs API (`previous-runs-api.open-meteo.com`), modèles `ecmwf_ifs025`, `gfs_seamless`,
  `icon_seamless`, `temperature_2m_previous_day{N}` horaire, fuseau local. x = moyenne des trois modèles du maximum des
  24 heures locales de D. Deux variantes :
  - N = 2 (PRINCIPALE) : prévision d'il y a 48 h, entièrement connue à T_dec (midi local de la veille de D). Sans fuite, un peu
    plus ancienne que celle dont on disposerait vraiment.
  - N = 1 (optimiste, descriptive) : peut contenir un cycle du modèle publié jusqu'à environ 12 h après T_dec. Sert de borne haute.
- Prix : `data-api.polymarket.com/v2/prices-history` du jeton OUI, `as_of` = T_dec (décalage horaire d'hiver, à une heure près
  en octobre). Point retenu si timestamp + resolution_seconds <= T_dec et âge <= 6 h. Marché créé avant T_dec.
  Seules les tranches proches de la prévision sont téléchargées : indice de la tranche contenant x (N = 1 ou N = 2) plus ou
  moins 2. Un événement dont la prévision manque est écarté et compté.
- Le prix est un dernier prix, pas un carnet : prix d'achat supposé = prix + 0,02 (OUI) ou (1 - prix) + 0,02 (NON).

## Modèle (figé)
Tranche = P(arrondi(Y) dans la tranche) avec Y = x + b + sigma x Z (arrondi à l'entier °C, moitié vers le haut ; °F pour les
États-Unis, comme le test en temps réel). Ajustement sur la période de découverte (D <= 19/11/2026), maximum de la vraisemblance
de la tranche gagnante :
- Modèle A : un biais b et un sigma pour toutes les stations.
- Modèle B (PRINCIPAL) : un biais par station b_s = w x (moyenne des (centre de la tranche gagnante - x) de la station) +
  (1 - w) x b_global, avec w = n_s / (n_s + 10), tranches ouvertes exclues du calcul du biais ; puis sigma par maximum de
  vraisemblance (grille 0,3 à 4 au pas de 0,05).

## Pari (figé)
Sur la période de confirmation (D >= 20/11/2026), parmi les côtés (OUI et NON) des tranches téléchargées : admissible si le prix
d'achat est dans [0,02 ; 0,98]. Gain espéré = probabilité du modèle - prix d'achat - frais (0,01 x p x (1 - p)). On prend
le côté au gain espéré maximal s'il est >= 0,05 ; un seul pari par événement ; une share jusqu'à la résolution.

## Décision
- Test DÉCISIF : modèle B, variante N = 2, spread supposé 0,02, période de confirmation. Gain moyen par share ; borne basse =
  la plus basse des deux bornes bootstrap à 95 % (tirage des événements, puis tirage des jours D ; 3 000 tirages, graine 1) ;
  moitiés chronologiques.
- Piste « à confirmer » (le test en temps réel tranchera) seulement si borne basse > 0 ET gain total positif dans les deux
  moitiés, avec au moins 250 paris sur 8 jours D au moins. Moins de 250 paris : « insuffisant ».
- Si la borne basse est <= 0 en N = 2 mais > 0 en N = 1 : ambigu, la fuite possible de N = 1 ne permet pas de conclure.
  Si elle est <= 0 dans les deux : abandon de l'idée « prévisions publiques contre prix » sous cette forme.
- Descriptif seulement : modèle A, N = 1, spreads supposés 0 / 0,01 / 0,04, résultats en découverte (en échantillon),
  tranche favorite du marché contre celle du modèle, chaque modèle de prévision seul.

## Limites connues d'avance
- Prix supposés, pas de carnet : le vrai prix d'achat peut être plus élevé (spreads de 2 à 4 c observés au centre).
- Le modèle ne voit que des prévisions déterministes (pas de dispersion d'ensemble) : sigma l'absorbe.
- 51 jours seulement, une seule saison (hiver boréal).
- Le meilleur de plusieurs côtés est choisi sur un modèle ajusté : le biais d'optimisme est contrôlé par l'ajustement en
  découverte et le test en confirmation, pas par la correction du test.

# Règle FIGÉE : prévisions météo publiques contre prix des marchés « température maximale »

Écrite le 15/12/2026 avant toute observation de ce test. Lecture seule, aucun ordre réel.
Question : une prévision d'ensemble gratuite, corrigée d'un biais, donne-t-elle une probabilité de tranche meilleure que le
prix du marché, au point de gagner de l'argent après frais et écart acheteur-vendeur ?

À priori faible : les opérateurs utilisent les mêmes modèles. Le test sert à le vérifier, pas à le supposer.

## Marchés
- Slugs `highest-temperature-in-{ville}-on-{mois}-{jour}-{année}-{tranche}` (Gamma `/markets/keyset`, `closed=false`).
  Un événement = une ville et un jour, 11 tranches (10 intervalles et deux bouts ouverts). Environ 49 villes par jour.
- Règlement (lu dans la description du marché) : température maximale des relevés METAR routiniers de l'aéroport
  indiqué dans `resolutionSource` (`ids=ICAO`), jour local du relevé. Valeur arrondie à l'entier : °C pour la plupart des villes
  (la moitié va vers le haut, -1,7 compte -2), °F pour les villes américaines (tranches de 2 °F).
- Hors champ, comptés et signalés : événements sans station METAR (ex. Hong Kong), tranches non reconnues ou qui ne
  recouvrent pas tous les entiers, événements avec un nombre de tranches différent de 11. Les marchés « lowest-temperature »
  sont exclus : volume médian de 65 $ par événement, donc sans objet.

## Observation (tout est connu à l'instant T)
- Un relevé toutes les heures. Chaque événement est observé UNE fois, au premier relevé situé entre T_dec et T_dec + 3 h,
  avec T_dec = midi local de la veille du jour D (décalage horaire de la station fourni par Open-Meteo).
  Un événement manqué (PC éteint) n'est pas rattrapé : il est compté.
- À T on enregistre : le carnet (meilleur achat et vente, tailles) du OUI et du NON de chacune des 11 tranches ; la prévision
  d'ensemble Open-Meteo (`ensemble-api.open-meteo.com`, modèles `ecmwf_ifs025` : 51 membres, `gfs025` : 31 membres,
  `temperature_2m` horaire, fuseau local) : maximum de chaque membre sur les 24 heures locales de D. Il faut 60 membres complets au moins.
- Coordonnées des stations : `aviationweather.gov/api/data/stationinfo`.
- Aucune prévision n'est récupérée après coup : tout est horodaté au moment de la décision, donc pas de look-ahead.

## Modèle (figé)
Pour un membre m de maximum x_m (°C), la température simulée est Y = x_m + b + sigma x Z, avec Z normale centrée réduite.
Probabilité d'une tranche = moyenne sur les membres de P(arrondi(Y) dans la tranche). En °F : Y_F = 1,8 Y + 32.
Les deux paramètres (b = biais en °C, sigma = écart typique en °C) sont estimés UNE SEULE FOIS :
- Ensemble d'ajustement : événements de date D <= 19/12/2026 (D = 16, 17, 18, 19), résolus.
- Méthode : maximum de la vraisemblance de la tranche gagnante, grille b dans [-2 ; 2], sigma dans [0,3 ; 4], d'abord au pas
  de 0,25 puis au pas de 0,05 autour de l'optimum. Un seul couple pour toutes les villes.
- Commande `python meteo_temps_reel.py fit`, autorisée seulement à partir du 21/12/2026 00:00 UTC, et si tous les événements
  de l'ajustement observés sont résolus. Elle écrit `data_meteo/params.json` en création exclusive : impossible de refaire
  l'ajustement. Le 20/12 est une journée tampon (ni ajustement, ni test).

## Pari (figé, appliqué au test seulement)
Ensemble de test : événements de date D comprise entre le 21/12/2026 et le 15/01/2027.
Pour chaque événement, parmi les 22 côtés (OUI et NON des 11 tranches) :
- Admissible si le meilleur ask est dans [0,02 ; 0,98] et la taille au meilleur ask est de 5 shares au moins.
- Gain espéré = probabilité du modèle - ask - frais (taux du marché x (ask x (1 - ask)) ^ exposant).
- On prend le côté au gain espéré maximal, S'IL EST >= 0,05. Au plus UN pari par événement. Une share au meilleur ask,
  gardée jusqu'à la résolution. Pas de filtre de volume.
- Résolution : `outcomePrices` de Gamma une fois clos.

## Décision
- Gain moyen par share = (paiement - ask - frais) moyen sur les paris du test.
- Borne basse = la plus basse de deux bornes bootstrap à 95 % (3 000 tirages, graine 1) : en tirant les événements, puis en tirant
  les jours (les villes d'un même jour partagent la météo).
- On décide à partir de 250 paris résolus répartis sur 8 dates D au moins.
- Piste CANDIDATE seulement si borne basse > 0 ET gain total positif dans chacune des deux moitiés chronologiques. Sinon abandon.
- Au 15/01/2027 (dernier jour D), on rapporte ce qu'on a. Si le seuil n'est pas atteint ou si la borne basse est <= 0 :
  « non démontré », abandon.
- Une seule hypothèse décisive (un seul seuil de 0,05, un seul modèle). Tout le reste est descriptif et ne décide rien :
  seuils 0,03 et 0,08, résultat sur l'ensemble d'ajustement (en échantillon), score logarithmique du modèle contre celui du
  marché (prix milieu normalisé sur les 11 tranches), prévision ECMWF seule contre GFS seule.

## Limites connues d'avance
- Le maximum horaire d'un modèle sous-estime le maximum des relevés hors heure : b le corrige en moyenne, pas par ville.
  Un biais par station n'est pas estimé (4 jours d'ajustement ne le permettent pas). Si ce modèle simple échoue, cela
  n'écarte pas une version avec correction par station : ce serait un autre test, avec sa propre règle.
  Constaté sur le premier relevé du 15/12 (avant tout résultat, règle inchangée) : pour Varsovie le 16/12, la moyenne des
  82 membres est de 4,2 °C alors que le marché est centré sur 6 °C. L'écart vient soit d'un biais du modèle à cet aéroport,
  soit d'informations que le marché utilise et pas nous. Le test tranche, pas cette note.
- Une seule share au meilleur prix : la profondeur est enregistrée, l'effet d'une taille plus grande n'est pas testé.
- Les marchés sont petits (volume médian de 4 000 $ par événement) : même un vrai avantage rapporterait peu en euros.
- Un PC éteint fait manquer des événements. Absence indépendante des résultats, mais moins de données.
- Prévisions : Open-Meteo (données ouvertes, licence CC BY 4.0), non commercial. À citer dans toute publication.

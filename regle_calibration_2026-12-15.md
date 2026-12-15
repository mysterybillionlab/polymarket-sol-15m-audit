# Règle FIGÉE : où les prix Polymarket sont-ils faux ? (calibration par catégorie)

Écrite le 15/12/2026 avant tout calcul de résultat (seuls la forme des réponses des API et le nombre de marchés d'une
journée ont été regardés). Lecture seule, aucun ordre réel.

## Marchés
- Gamma `/markets/keyset`, `closed=true`, volume total >= 10 000 $, date de fin dans :
  - découverte : du 01/05/2026 au 31/08/2026 inclus ;
  - confirmation : du 01/09/2026 au 07/12/2026 inclus.
- Exclus : marchés "Up or Down" à court terme (slug contenant `updown` ou `up-or-down`) ; marchés dont les paiements
  ne font pas 1 au total.
- Catégorie = première de cette liste présente dans les tags : Météo (Weather) ; Sport (Sports, Games, Esports) ;
  Crypto ; Géopolitique (Geopolitics, World) ; Économie (Economy, Finance, Business) ; Tech (Tech, AI, Science) ;
  Culture (Culture, Pop Culture, Movies, Music) ; Politique (Politics, Elections) ; sinon Autre.
- Échantillon : par catégorie et par période, 300 événements au plus et 2 marchés par événement au plus, choisis par
  empreinte de l'identifiant (indépendant des résultats), parmi les marchés utilisables à au moins un instant.

## Prix et pari
- Date de référence R : `gameStartTime` s'il existe (sport), sinon `endDate`.
- Instants : T = R - 1 jour et R - 7 jours. Marché utilisable à T seulement s'il avait été créé au moins 1 jour avant T
  et n'était pas encore clos (`closedTime` > T).
- Prix : dernier point Data API v2 (`as_of`=T) dont la fenêtre finit avant T, vieux de 12 h au plus.
- On achète 1 share d'un côté au prix q (côtés dont le prix est dans [0,02 ; 0,98]) et on garde jusqu'à la résolution.
- Coût = p + frais, avec p = q + 2 c et frais = taux du marché x (p x (1-p)) ^ exposant. Aussi affiché avec 0 et 1 c.

## Cases
catégorie (et "toutes") x instant x tranche de prix [0,02 ; 0,10 ; 0,30 ; 0,70 ; 0,90 ; 0,98] x côté (les deux ;
"Yes" ; "No", ces deux derniers sur les marchés Yes/No seulement). Environ 300 cases.

## Décision (spread 2 c)
- Borne basse = la plus basse entre l'IC95 bootstrap rééchantillonné par événement (3000 tirages, graine 1) et
  l'intervalle de Wilson sur la fréquence de gain (effectif = nombre d'événements) moins le coût moyen.
- Découverte : au moins 100 paris et 30 événements, borne basse > 0.
- Confirmation, seulement pour les cases qui ont passé : au moins 50 paris et 20 événements, borne basse > 0.
- Une case confirmée est une piste, pas un edge : elle doit encore réussir un test en temps réel sur de nouveaux
  marchés, écrit à part, avant toute conclusion.
- Aucune case confirmée : piste abandonnée.

## Limites connues d'avance
- Le filtre de volume utilise le volume total, qui n'est connu qu'après T.
- Le spread passé est inconnu (2 c supposés) ; il peut être bien plus large sur les petits marchés.
- `endDate` peut avoir été modifiée après coup par la plateforme.
- Environ 300 cases : près de 8 faux positifs attendus en découverte, moins de 1 après confirmation.
- L'argent reste immobilisé jusqu'à la résolution (durée médiane affichée).

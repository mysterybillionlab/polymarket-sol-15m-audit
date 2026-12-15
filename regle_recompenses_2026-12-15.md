# Règle FIGÉE : les récompenses de liquidité paient-elles plus que les pertes ?

Écrite le 15/12/2026 avant tout enregistrement. Simulation : aucun ordre réel.

## Formule de Polymarket (documentation lue le 15/12/2026)
`S(v, s) = ((v - s) / v)^2`, v = écart maximal récompensé, s = écart de l'ordre au milieu. Carnet échantillonné chaque
minute, `c = 3`. Si le milieu est dans [0,10 ; 0,90], un seul côté compte pour 1/3 ; sinon les deux côtés sont
obligatoires. Paiement quotidien, minimum 1 $.

## Choix des marchés (une seule fois, au démarrage, enregistré)
- Récompense >= 5 $/jour, marché ouvert, fin prévue à plus de 10 jours, hors "Up or Down".
- Au moment du choix : milieu entre 0,05 et 0,95 et écart entre bid et ask (niveaux ignorés ci-dessous) de 0,10 au plus.
- Ordre virtuel : un achat Yes et un achat No de `rewards_min_size` shares chacun.
- Groupe A : 60 marchés (un par événement) à la plus forte récompense estimée par $ immobilisé sur le carnet du moment
  (moyenne des deux variantes).
- Groupe B : 60 marchés au hasard (empreinte), un par événement, parmi les événements absents du groupe A.

## Stratégie simulée
- Milieu = milieu entre meilleur bid et meilleur ask en ignorant les niveaux de moins de `rewards_min_size` shares
  (hypothèse : la formule exacte du "milieu ajusté" n'est pas publiée).
- Deux variantes : "proche" d = 0,25 v ; "loin" d = 0,70 v (au moins 1 tick, arrondi en s'éloignant du milieu).
- Achat Yes à milieu - d, achat No à 1 - milieu - d, replacés toutes les 30 s. Position nette plafonnée à la taille de
  l'ordre ; au plafond, ce côté n'est plus coté.
- Exécution : trade taker réel contre notre côté pendant les 30 s suivantes, à notre prix ou mieux ("contact"), ou
  strictement mieux ("traversé"). L'ordre est alors exécuté en entier.
- Récompense estimée : part = notre score / (notre score + score des autres), avec score des autres = (Q1 + Q2) / 2 du
  carnet, qui est une borne haute (notre part est donc sous-estimée). Moyenne sur la journée x récompense du marché ;
  moins de 1 $ compte pour 0. Le multiplicateur "en match" est ignoré.
- Gain du jour = récompense + variation de (espèces + position au milieu). À la fin, la position restante est liquidée
  au meilleur prix opposé, frais taker compris.

## Décision (après 5 jours UTC complets, couverture >= 90 %)
Une variante est candidate seulement si, avec les exécutions "contact" ET "traversé" :
- la borne basse de l'IC95 du gain net moyen par marché et par jour est > 0 (rééchantillonnage par événement,
  3000 tirages, graine 1) ;
- le total reste > 0 sans le meilleur marché ;
- le total est > 0 dans chaque moitié de la période.

Les groupes A et B sont jugés séparément. Sinon : abandon.

## Limites connues d'avance
- Notre ordre n'est pas dans le vrai carnet : les autres ne réagissent pas à lui.
- La place dans la file d'attente est inconnue.
- Un vrai ordre immobilise du capital ; les concurrents peuvent s'adapter.

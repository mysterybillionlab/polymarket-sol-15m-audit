# Règle FIGÉE : favori en maker à 14 min, sur l'historique des échanges (01/10 au 06/12/2026)

Écrite le 15/12/2026 avant tout calcul de ce test. Lecture seule, aucun ordre réel. Reprend `regle_maker_2026-12-14.md`
(test en direct, qui continue) en remplaçant le carnet enregistré par ce qu'on peut déduire des échanges passés.
Mêmes créneaux que `regle_favori_historique_2026-12-15.md` (fichier `data_favori_hist/slots.jsonl`).

## Reconstruction du carnet à t = ts + 840 s (échanges `taker_only`, fenêtre ]ts + 750 s ; ts + 840 s])
Un acheteur au marché paie le meilleur ask, un vendeur au marché reçoit le meilleur bid ; le carnet d'un jeton est le miroir de
celui du jeton opposé (bid Haut = 1 - ask Bas).
- Preuve de bid Haut : vente de Haut au prix x (bid = x), ou achat de Bas au prix y (bid = 1 - y).
- Preuve d'ask Haut : achat de Haut au prix x (ask = x), ou vente de Bas au prix y (ask = 1 - y).
- On garde la preuve la plus récente de chaque sorte (même seconde : bid le plus haut, ask le plus bas). Il en faut une de
  chaque sorte, avec ask >= bid et ask - bid <= 0,05, sinon créneau écarté et compté.
- Mid Haut = (bid + ask) / 2. Favori : Haut si mid >= 0,5, sinon Bas (bid Bas = 1 - ask Haut). Créneau retenu si le mid du favori
  est dans [0,65 ; 0,92]. b = bid du favori.

## Ordre virtuel (identique à la règle d'origine)
Achat de 1 share au prix b, actif de t + 0,5 s à t + 30 s (échanges avec ts + 840 s < timestamp <= ts + 870 s), puis annulé.
Exécuté si, dans cette fenêtre, il y a un échange sur le jeton favori à un prix strictement inférieur à b, ou sur le jeton opposé
à un prix strictement supérieur à 1 - b (tolérance 1e-6). Le troisième critère d'origine (l'ask descend à b) n'est pas observable :
exécutions sous-estimées, donc estimation prudente.

## Mesure et décision
- Gain d'un ordre exécuté = gagné - b - 0,01 x b x (1 - b) (frais maker réels non vérifiés). Stress : coefficient 0,07.
- Afficher : créneaux retenus, exécutions, taux, gain moyen, erreur-type, borne basse = la plus basse de deux bornes bootstrap à
  95 % (3 000 tirages, graine 1 ; tirage des créneaux, puis tirage des jours UTC), gain des ordres NON exécutés (sélection adverse).
- Conclure à partir de 150 exécutions (seuil d'origine). Piste CANDIDATE seulement si borne basse (coefficient 0,01) > 0.
  Moins de 150 exécutions : « insuffisant ». Sinon abandon.
- Descriptif seulement : ordre un cent sous le bid estimé (b - 0,01), coefficient 0,07, résultats par mois.

## Contrôle de la reconstruction (hors test)
Sur les créneaux du recorder réel (`data_v4/`, depuis le 14/12/2026 12:15 UTC), comparer le bid et l'ask reconstruits au meilleur bid
et au meilleur ask enregistrés à ts + 840 s.

## Limites connues d'avance
Carnet déduit d'échanges parfois vieux de plusieurs secondes ; pas de file d'attente (un ordre au prix b exact n'est jamais
exécuté) ; taille d'ordre d'une share ; les échanges d'une seconde ne sont pas ordonnés entre eux ; frais maker réels inconnus.

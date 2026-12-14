# Règle FIGÉE : les types de portefeuilles gagnent-ils hors échantillon ?

Écrite le 14/12/2026 APRÈS le profilage sur 7 jours et AVANT tout découpage par période des types.
Motif : "taker informé" est défini par un markout positif, mesuré sur les mêmes trades que le gain : un
portefeuille chanceux a mécaniquement les deux. Le résultat sur 7 jours est donc en partie circulaire.

- Classement avec les mêmes seuils que `regle_profils_2026-12-14.md`, sur les 384 premiers créneaux (4 jours),
  portefeuilles présents sur au moins 17 créneaux (30 x 4/7).
- Mesure sur les 288 derniers créneaux (3 jours) : gain par type, nombre de portefeuilles gagnants, IC95 du gain
  du groupe par jour (rééchantillonnage des créneaux, 3000 tirages, graine 1).
- "Taker informé" confirmé seulement si le gain du groupe en test a une borne basse > 0 ET au moins 60 % de ses
  portefeuilles présents en test sont gagnants.
- Limite : la fenêtre de 7 jours est recalculée au lancement, donc décalée de quelques heures par rapport au
  premier profilage.

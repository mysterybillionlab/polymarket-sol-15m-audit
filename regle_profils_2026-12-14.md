# Règle FIGÉE : d'où vient le gain des portefeuilles SOL 15m ?

Écrite le 14/12/2026 pendant le téléchargement de l'étude des gains, avant d'en voir le moindre résultat.
Portefeuilles présents sur au moins 30 créneaux (7 jours). Adresses remplacées par une empreinte.

## Mesures par portefeuille
- % maker : part des shares exécutées en maker.
- % apparié : part des shares achetées qui ont leur opposé (Up et Down) dans le même créneau.
- coût de paire : prix moyen payé en Up + prix moyen payé en Down sur les créneaux appariés.
- % deux côtés : part de ses créneaux où il achète Up ET Down.
- % fin : part des shares traitées dans la dernière minute (t >= 840 s).
- markout 30 s (takers) : prix du même token 20 à 40 s après, moins prix payé (signe inversé pour une vente).
- décomposition du gain : "paires" (paires appariées x (1 - coût de paire)) et "directionnel" (le reste).

## Classement (dans cet ordre, le premier qui s'applique)
1. Arbitragiste de paires : apparié >= 70 % et coût de paire < 1.
2. Teneur de marché : maker >= 70 % et deux côtés >= 50 %.
3. Fin de créneau : fin >= 60 %.
4. Taker informé : maker < 30 %, apparié < 30 %, markout 30 s > +1 c.
5. Taker directionnel sans avance visible : maker < 30 %, apparié < 30 %.
6. Mixte.

## Ce que ces données ne voient pas
Couverture sur Binance ou ailleurs ; ordres annulés ; délai à la milliseconde (horodatage à la seconde) ;
plusieurs portefeuilles d'une même personne. Un "splits/merges" n'apparaît que dans l'activité du portefeuille.

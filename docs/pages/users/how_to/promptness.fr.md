# Promptitude : les soumissions sont-elles envoyées à temps ?

La **promptitude** indique combien des soumissions attendues d'un formulaire ont été reçues **à temps**, **en retard**, ou sont encore **manquantes**, à partir d'une échéance que vous définissez dans les paramètres du formulaire.

Par exemple, pour un rapport mensuel, vous pouvez décider que la soumission est attendue 10 jours après la fin du mois. Un rapport envoyé le 8 du mois suivant est à temps, un rapport envoyé le 15 est en retard, et l'absence de rapport est une soumission manquante.

## Comment ça marche

Pour un formulaire et une période (par exemple novembre 2026), IASO vérifie chaque unité d'organisation qui doit soumettre le formulaire :

| Statut | Signification |
|---|---|
| **À temps** | La première soumission a été reçue au plus tard à l'échéance (le jour de l'échéance est inclus). |
| **En retard** | La première soumission a été reçue après l'échéance. |
| **Manquante** | Aucune soumission n'a été reçue pour cette période. |

L'**échéance** est le dernier jour de la période, plus le **délai de grâce** que vous définissez sur le formulaire. Avec un formulaire mensuel et un délai de grâce de 10 jours, l'échéance pour novembre 2026 est le 10 décembre 2026.

Les unités d'organisation qui doivent soumettre le formulaire sont celles des **types d'unités d'organisation** (ou des **groupes d'unités d'organisation**) sélectionnés dans les paramètres du formulaire.

## 1. Définir l'échéance sur le formulaire

1. Allez dans **Menu > Formulaires** et ouvrez le formulaire.
2. Vérifiez que la **Périodicité** est définie (mois, trimestre…) : la promptitude ne fonctionne que pour les formulaires soumis une fois par période.
3. Remplissez **Délai de grâce pour les soumissions dans les délais (jours)** : le nombre de jours après la fin de la période pendant lesquels les soumissions sont encore à temps. `0` signifie que l'échéance est le dernier jour de la période.
4. Enregistrez le formulaire.

![Délai de grâce dans les paramètres du formulaire](./promptness_attachments/promptness_form_settings.png)

Un formulaire sans délai de grâce n'a pas de promptitude : la page vous demande de le définir dans les paramètres du formulaire.

## 2. Ouvrir la page de promptitude

Il y a deux façons :

- Depuis le menu : **Formulaires > Stats > Promptitude**.
- Depuis le formulaire : cliquez sur le lien **Promptitude** en bas de la page du formulaire.

![Lien Promptitude sur la page du formulaire](./promptness_attachments/promptness_form_link.png)

La page vous demande de **définir 3 filtres**, car la promptitude est calculée pour un formulaire, sur une période, sous une unité d'organisation parente. Cliquez sur **Ajouter des filtres**, ou sur **Parcourir les formulaires** si vous préférez partir d'un formulaire.

![Filtres de promptitude](./promptness_attachments/promptness_filters.png)

| Filtre | Que choisir |
|---|---|
| **Formulaire** (obligatoire) | Le formulaire à analyser. Seuls les formulaires avec une périodicité sont listés. |
| **Période** (obligatoire) | La période à analyser, par exemple un mois. Elle suit la périodicité du formulaire. |
| **Unité d'org. parent** (obligatoire) | Le tableau liste ses enfants, par exemple les provinces d'un pays. |
| **Promptitude** | Les statuts à afficher : à temps, en retard, manquantes. Retirez un statut pour le masquer des totaux et du tableau. |
| **Types d'unités d'org.** | Laissez vide pour lister les enfants directs de l'unité d'organisation parente, ou sélectionnez des types pour lister toutes les unités d'organisation de ces types en dessous. |

Cliquez sur **Appliquer**.

## 3. Lire les résultats

![Totaux de promptitude](./promptness_attachments/promptness_results_top.png)

- **Échéance** : l'échéance de la période, avec le délai de grâce utilisé et un lien vers les **paramètres du formulaire**. Tant que l'échéance n'est pas passée, la page indique **Période en cours · chiffres provisoires**.
- **Totaux** pour l'unité d'organisation parente :
    - **Soumissions attendues** : le nombre d'unités d'organisation qui doivent soumettre.
    - **Complétude** : la part des soumissions attendues reçues, à temps ou en retard.
    - **À temps**, **En retard** et **Manquantes** : le nombre de soumissions dans chaque statut, et leur part des soumissions attendues.

![Tableau de promptitude](./promptness_attachments/promptness_results_table.png)

Le tableau liste les unités d'organisation sous l'unité d'organisation parente, avec les mêmes chiffres pour chacune : **Attendues**, **À temps**, **En retard**, **Manquantes** (avec leurs pourcentages), **Reçues** et **Complétude**. La barre **Répartition** montre les trois statuts d'un coup d'œil. Cliquez sur la flèche au début d'une ligne pour voir les enfants d'une unité d'organisation, ou sur **Ouvrir les soumissions** pour voir les soumissions derrière les chiffres.

Dans l'exemple ci-dessus, 521 soumissions sont attendues en République démocratique du Congo pour novembre 2026 : 312 ont été reçues à temps (60 %), aucune en retard et 209 sont encore manquantes (40 %).

## Bon à savoir

- Une soumission est **à temps ou en retard selon la date à laquelle le serveur la reçoit**, et non la date à laquelle elle a été créée sur le téléphone. Une soumission créée à temps mais envoyée après l'échéance (par exemple depuis un téléphone hors ligne) est en retard.
- Si une unité d'organisation a envoyé plusieurs soumissions pour la période, seule la **première** compte.
- Seules les unités d'organisation avec le statut **Valide** sont comptées.
- Il faut les mêmes permissions que pour les statistiques de complétude.
- Pour les développeurs : voir l'[API PromptnessStats](../../dev/reference/API/promptness_stats.md).

# Données personnelles (PII) : masquer les réponses sensibles à certains utilisateurs

Certains formulaires collectent des **données personnelles**, par exemple le nom ou le numéro de téléphone d'un patient. IASO peut masquer ces réponses aux utilisateurs qui n'en ont pas besoin, tout en leur laissant travailler avec les autres réponses des mêmes soumissions.

Le principe est simple : sur le formulaire, vous listez les questions qui **ne contiennent pas** de données personnelles. Toutes les autres questions sont traitées comme des données personnelles et sont masquées aux utilisateurs qui n'ont pas la permission dédiée.

## Comment ça marche

| Qui | Ce qu'ils voient dans les soumissions du formulaire |
|---|---|
| Utilisateurs avec la permission **Voir les données personnelles (PII) des soumissions** | Toutes les questions. |
| Les autres utilisateurs | Seulement les questions listées comme **sans données personnelles** sur le formulaire. |

Un formulaire sans réglage de données personnelles n'est pas restreint : tout le monde voit toutes ses questions. Les formulaires existants ne sont donc pas affectés tant que vous ne les paramétrez pas.

## 1. Indiquer que le formulaire contient des données personnelles

1. Allez dans **Menu > Formulaires** et ouvrez le formulaire.
2. Cochez **Ce formulaire contient des données personnelles (PII) : masquer les questions non listées ci-dessous aux utilisateurs sans la permission PII**.
3. Dans **Questions sans données personnelles (non-PII)**, sélectionnez les questions qui peuvent être montrées à tout le monde (par exemple la tranche d'âge, la date ou le diagnostic).
4. Enregistrez le formulaire.

![Réglages des données personnelles dans le formulaire](./personal_data_attachments/personal_data_form_settings.png)

!!! warning "Une question non listée est masquée"
    Seules les questions que vous sélectionnez sont visibles par les utilisateurs sans la permission. Toute autre question est traitée comme une donnée personnelle, **y compris les questions ajoutées dans une version ultérieure du formulaire**. Après avoir téléversé une nouvelle version, vérifiez la liste.

Pour ne plus restreindre le formulaire, décochez la case et enregistrez : tous les utilisateurs voient de nouveau toutes les questions.

## 2. Donner la permission aux utilisateurs qui en ont besoin

Les utilisateurs qui doivent voir les données personnelles (par exemple le gestionnaire de données ou le superviseur clinique) ont besoin de la permission **Voir les données personnelles (PII) des soumissions**.

1. Allez dans **Menu > Admin > Utilisateurs** et ouvrez l'utilisateur.
2. Dans **Permissions**, cochez **Voir les données personnelles (PII) des soumissions**.
3. Enregistrez.

![La permission sur les données personnelles dans les permissions de l'utilisateur](./personal_data_attachments/personal_data_user_permission.png)

Sans cette permission, un utilisateur peut toujours voir, filtrer et exporter les questions listées comme sans données personnelles.

## 3. Ce que voient les autres utilisateurs

Sur les pages qui affichent des soumissions ou des entités, les utilisateurs sans la permission voient un bandeau **Certaines informations sont masquées**. Il explique que les questions contenant des données personnelles ne sont pas affichées et sont exclues des exports, et qu'ils peuvent demander la permission à un administrateur. Cela évite de confondre une question masquée avec une question sans réponse.

La restriction s'applique partout où les réponses apparaissent :

- la liste des **Soumissions** et le détail d'une soumission, y compris la comparaison de soumissions, la page de validation et l'historique des modifications ;
- les pages **Entités**, pour les réponses du formulaire de référence, et les doublons ;
- la revue des **demandes de modification d'unités d'organisation** ;
- les exports de soumissions (CSV, Excel et [Parquet](./export_data_as_parquet.md)) : les questions masquées sont exclues, même lorsqu'elles sont demandées explicitement.

## Bon à savoir

- Les **filtres, la recherche et le tri** sur une question masquée sont refusés. Sinon, un utilisateur pourrait retrouver la valeur par essais successifs.
- Les **photos et autres fichiers** ne sont affichés que s'ils appartiennent à une question qui n'est pas une donnée personnelle. Le lien vers le fichier XML brut d'une soumission est supprimé, car il contient toutes les réponses.
- Les **informations techniques** (l'identifiant de la soumission, la version du formulaire…) sont toujours affichées.
- Le **nom de la soumission** (`meta/instanceName`) est masqué sauf si vous le listez, car il est souvent construit à partir de noms.
- La restriction est appliquée par le serveur, elle s'applique donc aussi quand les données sont lues par l'API.

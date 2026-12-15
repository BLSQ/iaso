# Personal data (PII): hide sensitive answers from some users

Some forms collect **personal data**, for example the name or the phone number of a patient. IASO can hide these answers from the users who do not need them, while they keep working with the other answers of the same submissions.

The principle is simple: on the form, you list the questions that **do not** contain personal data. Every other question is treated as personal data and is hidden from the users who do not have the dedicated permission.

## How it works

| Who | What they see in the submissions of the form |
|---|---|
| Users with the permission **View personal data (PII) in submissions** | All the questions. |
| Other users | Only the questions listed as **without personal data** on the form. |

A form that has no personal data setting is not restricted: everybody sees all its questions. Existing forms are therefore not affected until you set them up.

## 1. Mark the form as containing personal data

1. Go to **Menu > Forms** and open the form.
2. Tick **This form contains personal data (PII): hide the questions not listed below to users without the PII permission**.
3. In **Questions without personal data (non-PII)**, select the questions that can be shown to everybody (for example the age group, the date or the diagnosis).
4. Save the form.

![Personal data settings in the form](./personal_data_attachments/personal_data_form_settings.png)

!!! warning "A question that is not listed is hidden"
    Only the questions you select are shown to the users without the permission. Any other question is treated as personal data, **including the questions you add in a later version of the form**. After uploading a new version, check the list.

To stop restricting the form, untick the box and save: all the users see all the questions again.

## 2. Give the permission to the users who need it

Users who must see the personal data (for example the data manager or the clinical supervisor) need the permission **View personal data (PII) in submissions**.

1. Go to **Menu > Admin > Users** and open the user.
2. In **Permissions**, tick **View personal data (PII) in submissions**.
3. Save.

![The personal data permission in the user permissions](./personal_data_attachments/personal_data_user_permission.png)

Without this permission, a user can still see, filter and export the questions listed as without personal data.

## 3. What the other users see

On the pages that show submissions or entities, the users without the permission see a banner **Some information is hidden**. It explains that the questions containing personal data are not shown and are left out of the exports, and that they can ask an administrator for the permission. This avoids mistaking a hidden question for an unanswered one.

The restriction applies everywhere the answers appear:

- the **Submissions** list and the details of a submission, including the comparison of submissions, the validation page and the history of changes;
- the **Entities** pages, for the answers of the reference form, and the duplicates;
- the review of **org unit change requests**;
- the exports of submissions (CSV, Excel and [Parquet](./export_data_as_parquet.md)): the hidden questions are left out, even when they are requested explicitly.

## Good to know

- **Filters, search and sorting** on a hidden question are refused. Otherwise, a user could find the value by trial and error.
- **Photos and other files** are only shown when they belong to a question that is not personal data. The link to the raw XML file of a submission is removed, because it contains all the answers.
- **Technical information** (the submission identifier, the form version…) is always shown.
- The **submission name** (`meta/instanceName`) is hidden unless you list it, because it is often built from names.
- The restriction is applied by the server, so it also applies when the data is read through the API.

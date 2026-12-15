# Promptness: are submissions sent on time?

**Promptness** tells you how many of the expected submissions of a form were received **on time**, **late**, or are still **missing**, based on a deadline that you define in the form settings.

For example, for a monthly report you can decide that the submission is expected 10 days after the end of the month. A report sent on the 8th of the next month is on time, one sent on the 15th is late, and no report at all is missing.

## How it works

For one form and one period (for example November 2026), IASO checks every org unit that is expected to submit the form:

| Status | Meaning |
|---|---|
| **On time** | The first submission was received on or before the deadline (the deadline day is included). |
| **Late** | The first submission was received after the deadline. |
| **Missing** | No submission was received for this period. |

The **deadline** is the last day of the period plus the **grace period** that you set on the form. With a monthly form and a grace period of 10 days, the deadline for November 2026 is 10 December 2026.

The org units expected to submit are the ones of the **org unit types** (or **org unit groups**) selected in the form settings.

## 1. Set the deadline on the form

1. Go to **Menu > Forms** and open the form.
2. Check that **Periodicity** is set (month, quarter…): promptness only works for forms that are submitted once per period.
3. Fill in **Promptness grace period (days)**: the number of days after the end of the period during which submissions are still on time. `0` means that the deadline is the last day of the period.
4. Save the form.

![Promptness grace period in the form settings](./promptness_attachments/promptness_form_settings.png)

A form without a grace period has no promptness: the page asks you to set it in the form settings.

## 2. Open the promptness page

There are two ways:

- From the menu: **Forms > Stats > Promptness**.
- From the form: click the **Promptness** link at the bottom of the form page.

![Promptness link on the form page](./promptness_attachments/promptness_form_link.png)

The page asks you to **set 3 filters**, because promptness is computed for one form, over one period, below one parent org unit. Click **Add filters**, or **Browse forms** if you prefer to start from a form.

![Promptness filters](./promptness_attachments/promptness_filters.png)

| Filter | What to choose |
|---|---|
| **Form** (required) | The form to analyse. Only forms with a periodicity are listed. |
| **Period** (required) | The period to analyse, for example a month. It follows the periodicity of the form. |
| **Parent org unit** (required) | The table lists its children, for example the provinces of a country. |
| **Promptness** | The statuses to show: on time, late, missing. Remove a status to hide it from the totals and the table. |
| **Org unit types** | Leave empty to list the direct children of the parent org unit, or select types to list all the org units of these types below it. |

Click **Apply**.

## 3. Read the results

![Promptness totals](./promptness_attachments/promptness_results_top.png)

- **Deadline**: the deadline of the period, with the grace period used and a link to the **form settings**. While the deadline is not over, the page says **Period in progress · figures are provisional**.
- **Totals** for the parent org unit:
    - **Expected submissions**: the number of org units expected to submit.
    - **Completeness**: the share of expected submissions received, on time or late.
    - **On time**, **Late** and **Missing**: the number of submissions in each status, and their share of the expected submissions.

![Promptness table](./promptness_attachments/promptness_results_table.png)

The table lists the org units below the parent org unit, with the same figures for each of them: **Expected**, **On time**, **Late**, **Missing** (with their percentages), **Received** and **Completeness**. The **Share** bar shows the three statuses at a glance. Click the arrow at the start of a row to see the children of an org unit, or **Open submissions** to see the submissions behind the figures.

In the example above, 521 submissions are expected in the Democratic Republic of the Congo for November 2026: 312 were received on time (60%), none late and 209 are still missing (40%).

## Good to know

- A submission is **on time or late according to the date the server receives it**, not the date it was created on the phone. A submission created on time but sent after the deadline (for example from a phone that was offline) is late.
- If an org unit sent several submissions for the period, only the **first one** counts.
- Only org units with the status **Valid** are counted.
- You need the same permissions as for the completeness statistics.
- For developers: see the [PromptnessStats API](../../dev/reference/API/promptness_stats.md).

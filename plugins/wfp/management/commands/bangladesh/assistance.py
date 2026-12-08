"""Steps (rations and medication given) of the Bangladesh visits.

In Bangladesh the rations are only read off the assistance forms, and the medication only off the medical forms: the
medical forms also record the rations, but the quantity really given is confirmed on the assistance form, and a ration
must not be counted twice. Every other form (anthropometric, registration, ...) gives no step.

The Bangladesh versions of the assistance forms give several rations at once (BSFP/NSEP totals, `_selected_<type>`
fields, `ration_repeat` group), another ration and oil; their earlier versions a single ration, read as in the other
countries (see ``steps.extract_rations``).
"""

import json

from plugins.wfp.answers import first_of, safe_float
from plugins.wfp.form_ids import BANGLADESH_MEDICAL_FORMS, BANGLADESH_RATION_FORMS
from plugins.wfp.steps import extract_medicines, extract_rations, given_items


OIL = "oil_ml"
SELECTED_RATION_PREFIX = "_selected_"
# How an assistance was given on the BSFP/NSEP assistance forms (`assistance_given`).
ASSISTANCE_KINDS = ("in_kind", "cash_voucher", "other")
# The ration types the BSFP/NSEP assistance forms add up in their totals.
TOTAL_RATION_TYPES = ("lns_mq", "wsb", "wsbp", "rusf", "cash_voucher", OIL)


def extract_bangladesh_steps(form_id, data):
    """The steps of a Bangladesh form: rations on the assistance forms, medication on the medical forms."""
    if form_id in BANGLADESH_RATION_FORMS:
        return given_items(extract_bangladesh_rations(data))
    if form_id in BANGLADESH_MEDICAL_FORMS:
        return given_items(extract_medicines(data))
    return []


def extract_bangladesh_rations(data):
    """Every ration given on a Bangladesh assistance form with its quantity.

    The rations added up in the BSFP/NSEP totals, else the rations selected, else the ones of the `ration_repeat`
    group, else the single ration of the form. Then the other ration given besides them, and the oil.
    """
    items = (
        _extract_total_rations(data)
        or _extract_selected_rations(data)
        or _extract_repeated_rations(data)
        or extract_rations(data)
        or _extract_single_assistance(data)
    )
    other_ration = _extract_other_ration(data)
    if other_ration:
        items.append(other_ration)
    oil = _extract_oil(data)
    if oil and not any(item["type"] == OIL for item in items):
        items.append(oil)
    return items


def _ration_quantity_fields(ration_type):
    """Fields that can hold the quantity of a ration type given with others.

    `_<type>_packets` on the PBWG forms; the totals on the child forms (e.g. `_total_wsb_packets`,
    `_total_number_of_sachets_rutf`, and `_total_lns_packets` for lns_mq), and `_lns_packets` for lns_mq on the
    BSFP/NSEP forms. The cash is in `_cash_amount` on the PBWG forms.
    """
    if ration_type == "cash_voucher":
        return ("_cash_total", "_cash_amount")
    if ration_type == OIL:
        return ("_oil_total_ml",)
    base = ration_type.split("_")[0]
    return (
        f"_{ration_type}_packets",
        f"_total_{ration_type}_packets",
        f"_total_{base}_packets",
        f"_total_number_of_sachets_{ration_type}",
        f"_{base}_packets",
    )


def _repeat_entries(data):
    """The entries of the `ration_repeat` group, filled once per ration given."""
    repeat = data.get("ration_repeat")
    if isinstance(repeat, str):
        try:
            repeat = json.loads(repeat)
        except ValueError:
            return []
    return [entry for entry in repeat if isinstance(entry, dict)] if isinstance(repeat, list) else []


def _named_ration(name, unit, quantity):
    """A ration typed in, named with its unit when given."""
    ration_type = str(name or "").strip()
    return {"type": f"{ration_type} ({unit})" if unit else ration_type, "quantity": safe_float(quantity, 0)}


def _extract_total_rations(data):
    """The rations of each type the BSFP/NSEP assistance forms add up in their totals (0 when the beneficiary opted
    out), then each assistance typed in as `other` in `ration_repeat`.
    """
    if data.get("_rations_active") is None and data.get("assistance_given") not in ASSISTANCE_KINDS:
        return []
    items = []
    for ration_type in TOTAL_RATION_TYPES:
        quantity = safe_float(first_of(data, *_ration_quantity_fields(ration_type)), 0)
        if quantity > 0:
            items.append({"type": ration_type, "quantity": quantity})
    for entry in _repeat_entries(data):
        if entry.get("assistance_given") == "other" and first_of(entry, "assistance_other_specify"):
            items.append(
                _named_ration(
                    entry["assistance_other_specify"],
                    first_of(
                        entry,
                        "_main_other_ration_unit_label",
                        "main_other_ration_unit",
                        "_assistance_other_ration_unit_label",
                        "assistance_other_ration_unit",
                    ),
                    first_of(entry, "main_other_ration_quantity", "assistance_other_ration_quantity"),
                )
            )
    return items


def _extract_selected_rations(data):
    """The rations selected, each in a `_selected_<type>` field. A selected type without a quantity is left out."""
    items = []
    for field, value in data.items():
        if not field.startswith(SELECTED_RATION_PREFIX) or value in (None, ""):
            continue
        ration_type = field[len(SELECTED_RATION_PREFIX) :]
        quantity = first_of(data, *_ration_quantity_fields(ration_type))
        if quantity is not None:
            items.append({"type": ration_type, "quantity": safe_float(quantity, 0)})
    return items


def _extract_repeated_rations(data):
    """The rations of the `ration_repeat` group: their type in `ration`, their quantity in `_<type>_packets_rep`,
    else the quantity typed in, and only then `_sachets_rep` (on the follow up forms it counts weeks, not packets).
    """
    items = []
    for entry in _repeat_entries(data):
        ration_type = str(entry.get("ration") or "").strip()
        if ration_type:
            quantity = first_of(
                entry, f"_{ration_type}_packets_rep", "manual_quantity", "quantity_manual", "_sachets_rep"
            )
            items.append({"type": ration_type, "quantity": safe_float(quantity, 0)})
    return items


def _extract_single_assistance(data):
    """The single ration given (or assistance typed in) on the earlier versions of the BSFP/NSEP assistance forms,
    its quantity in `ration_quantity` whatever its type.
    """
    ration_type = first_of(data, "ration_given", "assistance_other_specify")
    if not ration_type:
        return []
    quantity = safe_float(first_of(data, "ration_quantity", "main_other_ration_quantity"), 0)
    return [{"type": ration_type, "quantity": quantity}]


def _extract_other_ration(data):
    """The other ration given besides the main ones ("another ration provided"), or None."""
    name = first_of(data, "other_ration_specify")
    if not name or str(data.get("another_ration_provided")) == "0":
        return None
    return _named_ration(
        name, first_of(data, "_other_ration_unit_label", "other_ration_unit"), data.get("other_ration_quantity")
    )


def _extract_oil(data):
    """The oil given (in ml): `_total_oil_ml`, or `oil_ration` on the earlier versions of the forms, or None."""
    quantity = first_of(data, "_total_oil_ml")
    if quantity is None and data.get("oil_ration_given") == "yes":
        quantity = first_of(data, "oil_ration")
    quantity = safe_float(quantity, 0)
    return {"type": OIL, "quantity": quantity} if quantity else None

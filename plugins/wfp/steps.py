"""The steps of a visit (assistance given: rations, medication, non-food items), read off its submissions.

Used by the ETL in ``common`` for every country but Bangladesh, which reads its rations and medication off different
forms (see ``management.commands.bangladesh.assistance``) with the helpers of this module.
"""

from plugins.wfp.answers import first_of, safe_float


MALARIA_TREATMENT = "Malaria treatment"
OIL = "oil_ml"
CSB_TYPES = ("csb", "csb1", "csb2")
SACHETS = "_total_number_of_sachets"
SACHETS_RUTF = "_total_number_of_sachets_rutf"


def extract_assistance(data):
    """Extract all assistance items from form data.

    Returns a list of dicts with keys: type, quantity, ration_size.
    """
    items = []

    # --- Non-food items ---
    if data.get("net_given") == "yes" or data.get("net_given__bool__") == "1" or data.get("_net") == "1":
        items.append({"type": "Mosquito Net", "quantity": 1})

    if data.get("soap_given") == "yes" or data.get("soap_given__bool__") == "1" or data.get("_soap") == "1":
        items.append({"type": "Soap", "quantity": 1})

    items.extend(extract_medicines(data))
    items.extend(extract_rations(data))
    return given_items(items)


def given_items(items):
    """The items actually given (with a type)."""
    return [item for item in items if item.get("type") and item["type"] != ""]


def extract_medicines(data):
    """Extract the medicines given from form data."""
    items = []

    if data.get("ors_given") in ("Yes", "yes") or data.get("ors_given__bool__") == "1":
        items.append({"type": "ORS", "quantity": 1})

    med = data.get("medicine_given")
    if med not in (None, ""):
        items.append({"type": med, "quantity": 1})

    medication = data.get("medication")
    if medication not in (None, ""):
        for med_item in medication.split(" "):
            if med_item:
                items.append({"type": med_item, "quantity": 1})

    med2 = data.get("medicine_given_2")
    if med2 not in (None, ""):
        items.append({"type": med2, "quantity": 1})

    medication2 = data.get("medication_2")
    if medication2 not in (None, ""):
        for med_item in medication2.split(" "):
            if med_item:
                items.append({"type": med_item, "quantity": 1})

    if data.get("vitamins_given") == "1":
        items.append({"type": "Vitamin", "quantity": 1})

    if data.get("ab_given") == "1" or data.get("deworming") == "1":
        items.append({"type": "albendazole", "quantity": 1})

    if data.get("measles_vacc") == "1":
        items.append({"type": "Measles vaccination", "quantity": 1})

    if data.get("art_given") == "1":
        items.append({"type": "ART", "quantity": 1})

    anti_helminth = data.get("anti_helminth_given")
    if anti_helminth not in (None, ""):
        items.append({"type": anti_helminth, "quantity": 1})

    if data.get("treated_for_malaria__bool__") == "1" or data.get("treated_for_malaria") == "yes":
        items.append({"type": MALARIA_TREATMENT, "quantity": 1})

    return items


def extract_rations(data):
    """Extract ration / food assistance from form data.

    A ration is counted in the packets of its type the form computes (see ``ration_packet_fields``): the quantity
    really handed over, the one typed in when given manually. Only the forms (or versions) without them are read in
    sachets (`_total_number_of_sachets`, an estimate from the days until the next visit that can be a fraction, e.g.
    2.43 weeks of WSB++) or in their own unit (LNDF in kg). RUTF is only counted in sachets.
    """
    items = []
    if main_ration := _main_ration(data):
        items.append(main_ration)

    for field in ("ration_type_tsfp", "ration_type_otp"):
        if programme_ration := _program_ration(data, field):
            items.append(programme_ration)
            break

    if not items and (generic_ration := _generic_ration(data)):
        items.append(generic_ration)

    return items


def _main_ration(data):
    """The ration to distribute (`ration`, on the older forms)."""
    ration_type = data.get("ration_to_distribute") or data.get("ration")
    if not ration_type:
        return None
    return {
        "type": ration_type,
        "quantity": _packets(data, ration_type, SACHETS, "_csb_packets", "quantity"),
        "ration_size": _ration_size(data),
    }


def _program_ration(data, ration_type_field):
    """Extract ration information from TSFP or OTP forms."""
    ration_type = data.get(ration_type_field)
    if ration_type is None:
        return None
    ration = {"type": ration_type, "quantity": _packets(data, ration_type, SACHETS), "ration_size": _ration_size(data)}
    return ration


def _generic_ration(data):
    """The ration of `ration_type`, counted in its own unit: CSB in packets (else sachets), LNDF in kg, RUSF/RUTF in
    packets (else sachets) and the others in packets. Only the cash (CBT) has a ration size.
    """
    ration_type = data.get("ration_type")
    if not ration_type:
        return None

    ration_size = None
    if ration_type in CSB_TYPES:
        quantity = safe_float(first_of(data, "_csb_packets", SACHETS), 0)
    elif ration_type == "lndf":
        quantity = safe_float(data.get("_lndf_kgs"), 0)
    else:
        quantity = _packets(data, ration_type, default=None)
        if ration_type == "cbt":
            ration_size = _ration_size(data)
        elif quantity is None and ration_type in ("rusf", "rutf"):
            quantity = _sachets(data)

    return {"type": ration_type, "quantity": quantity or 0, "ration_size": ration_size or None}


def _packets(data, ration_type, *fallback_fields, default=0):
    """The packets given of a ration type, else the first of *fallback_fields* filled."""
    return safe_float(first_of(data, *ration_packet_fields(ration_type), *fallback_fields), default)


def _sachets(data):
    """The RUSF/RUTF sachets given: none when a total is left blank ("" or "." when it could not be calculated)."""
    fields = (SACHETS, SACHETS_RUTF)
    if any(data.get(field) in ("", ".") for field in fields):
        return 0
    return safe_float(first_of(data, *fields), 0)


def _ration_size(data):
    return first_of(data, "ration_size", "ration_limit")


def ration_packet_fields(ration_type):
    """Fields that can hold the packets given of a ration type.

    `_<type>_packets` on the PBWG and BSFP/NSEP forms (`_lns_packets` for lns_mq), the totals on the child forms (e.g.
    `_total_wsb_packets`, `_total_lns_packets` for lns_mq).
    """
    base = ration_type.split("_")[0]
    return (
        f"_{ration_type}_packets",
        f"_total_{ration_type}_packets",
        f"_total_{base}_packets",
        f"_{base}_packets",
    )


def ration_quantity_fields(ration_type):
    """Fields that can hold the quantity given of a ration type: its packets, else its sachets (e.g.
    `_total_number_of_sachets_rutf`). The cash is in `_cash_total`, or `_cash_amount` on the PBWG forms, and the oil
    in `_oil_total_ml`.
    """
    if ration_type == "cash_voucher":
        return ("_cash_total", "_cash_amount")
    if ration_type == OIL:
        return ("_oil_total_ml",)
    return (*ration_packet_fields(ration_type), f"_total_number_of_sachets_{ration_type}")

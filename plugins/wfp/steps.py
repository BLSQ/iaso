"""The steps of a visit (assistance given: rations, medication, non-food items), read off its submissions.

Used by the ETL in ``common`` for every country but Bangladesh, which reads its rations and medication off different
forms (see ``management.commands.bangladesh.assistance``) with the helpers of this module.
"""

from plugins.wfp.answers import first_of, safe_float


MALARIA_TREATMENT = "Malaria treatment"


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
    """Extract ration / food assistance from form data."""
    items = []

    # Primary ration fields (ration_to_distribute / ration)
    if data.get("ration_to_distribute") is not None or data.get("ration") is not None:
        quantity = safe_float(data.get("quantity"), 0)
        if data.get("_total_number_of_sachets") not in (None, ""):
            quantity = safe_float(data["_total_number_of_sachets"], 0)
        elif data.get("_csb_packets") is not None:
            quantity = safe_float(data["_csb_packets"], 0)

        ration_type = data.get("ration_to_distribute") or data.get("ration") or ""
        ration_size = data.get("ration_size") or data.get("ration_limit")

        if ration_type:
            items.append(
                {
                    "type": ration_type,
                    "quantity": quantity or 0,
                    "ration_size": ration_size,
                }
            )

    # TSFP-specific ration
    if data.get("ration_type_tsfp") is not None:
        quantity = 0
        if data.get("_total_number_of_sachets") not in (None, ""):
            quantity = safe_float(data["_total_number_of_sachets"], 0)
        items.append(
            {
                "type": data["ration_type_tsfp"],
                "quantity": quantity,
                "ration_size": data.get("ration_size") or data.get("ration_limit"),
            }
        )
    # OTP-specific ration
    elif data.get("ration_type_otp") is not None:
        quantity = 0
        if data.get("_total_number_of_sachets") not in (None, ""):
            quantity = safe_float(data["_total_number_of_sachets"], 0)
        items.append(
            {
                "type": data["ration_type_otp"],
                "quantity": quantity,
            }
        )
    # Generic ration type, unless the ration was already found above: `ration_type` is then only its label (e.g.
    # "WSB+" of "wsb"). The TSFP and OTP ration types are None here, as handled by the branches above.
    elif not items and (ration_type := first_of(data, "ration_type", "ration")):
        quantity = 0
        ration_size = ""

        if ration_type in ("csb", "csb1", "csb2"):
            quantity = safe_float(data.get("_csb_packets"), data.get("_total_number_of_sachets", 0))
        elif ration_type == "lndf":
            quantity = safe_float(data.get("_lndf_kgs"), 0)
        elif _get_ration_type_any(data) == "cbt":
            ration_size = data.get("ration_size") or data.get("ration_limit")
        elif ration_type in ("rusf", "rutf"):
            sachets = data.get("_total_number_of_sachets")
            sachets_rutf = data.get("_total_number_of_sachets_rutf")
            if sachets in ("", ".") or (sachets_rutf is not None and sachets_rutf in ("", ".")):
                quantity = 0
            else:
                quantity = safe_float(sachets or sachets_rutf, 0)

        items.append({"type": ration_type, "quantity": quantity, "ration_size": ration_size or None})

    return items


def _get_ration_type_any(data):
    """Get ration type from any of the possible fields."""
    return data.get("ration_type_tsfp") or data.get("ration") or data.get("ration_type") or data.get("ration_type_otp")

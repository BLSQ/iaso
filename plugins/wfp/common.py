"""WFP ETL - Under 5 children and PBWG, South Sudan

Rewrite of the ETL process for structuring IASO submission data
into the WFP analytics models (Beneficiary, Journey, Visit, Step).

Key improvements over v1:
- Supports unlimited journeys per beneficiary (v1 was limited to 2)
- Correctly tracks weight per journey (not per entity)
- Does not mutate source submission data
- Handles defaulters as journey-ending events
- Cleaner journey boundary detection based on admission forms
- Better code structure with clear separation of concerns

Usage:
    docker-compose run iaso manage etl_ssd all_data
"""

import logging
import traceback

from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from functools import reduce
from operator import or_

import sentry_sdk

from dateutil.relativedelta import relativedelta
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, CharField, Count, DateField, F, FloatField, Func, IntegerField, Q, Sum, Value, When
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Coalesce, Concat, Extract, ExtractMonth, ExtractYear, Substr
from django.utils import timezone

from iaso.models import Entity, EntityType, TaskLog
from iaso.models.base import Instance
from plugins.wfp.models import (
    NO_WEIGHT_GAIN,
    REFERRAL_TO_PHC,
    REFERRAL_TO_SC,
    Beneficiary,
    Dhis2SyncResults,
    Journey,
    MonthlyStatistics,
    ScreeningData,
    Step,
    Visit,
)


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Form classification
# ---------------------------------------------------------------------------

# Forms that definitively start a new journey (admission-only anthropometric
# forms). These are NOT used as followup forms.
JOURNEY_STARTING_FORMS = frozenset(
    [
        "Anthropometric visit child",
        "Anthropometric visit child_2",
        "Anthropometric visit child_U6",
        "wfp_coda_pbwg_anthropometric",
        "anthropometric_admission",
        "ng_pbwg_anthropometric",
        "ethiopia_anthro_child",
    ]
)

# All admission anthropometric forms (including ones also used as followup).
ADMISSION_FORMS = frozenset(JOURNEY_STARTING_FORMS | {"Anthropometric_BSFP_child_2", "PBWG_BSFP"})

# Anthropometric followup forms.
FOLLOWUP_FORMS = frozenset(
    [
        "child_antropometric_followUp_tsfp",
        "child_antropometric_followUp_otp",
        "child_antropometric_followUp_tsfp_2",
        "child_antropometric_followUp_otp_2",
        "antropometric_followUp_otp_u6",
        "Anthropometric_BSFP_child_2",
        "PBWG_BSFP",
        "wfp_coda_pbwg_luctating_followup_anthro",
        "wfp_coda_pbwg_followup_anthro",
        "anthropometric_second_visit_otp",
        "anthropometric_second_visit_tsfp",
        "ethiopia_child_antropometric_followUp_otp",
        "_ethiopia_child_antropometric_followUp_tsfp",
    ]
)

# All anthropometric forms (both admission and followup).
ALL_ANTHROPOMETRIC_FORMS = ADMISSION_FORMS | FOLLOWUP_FORMS

# Assistance forms (used for step extraction and defaulter detection).
ASSISTANCE_FORMS = frozenset(
    [
        "child_assistance_2nd_visit_tsfp",
        "child_assistance_follow_up",
        "child_assistance_follow_up_2",
        "assistance_admission_otp",
        "assistance_admission_2nd_visit_otp",
        "child_assistance_admission",
        "child_assistance_admission_2",
        "child_assistance_admission_2_u6",
        "assistance_u6",
        "Anthropometric_BSFP_child_2",
        "PBWG_BSFP",
        "wfp_coda_pbwg_assistance",
        "wfp_coda_pbwg_assistance_followup",
        "ng_pbwg_assistanceassistance_admission_otp",
        "ng_pbwg_assistance",
        "ethiopia_child_assistance_follow_up",
    ]
)

# Bangladesh has its own BSFP visit and medical forms.
BANGLADESH_BSFP_FORMS = frozenset({"bsfp_child_visit", "bsfp_pbwg_visit"})
BANGLADESH_BSFP_FOLLOWUP_FORMS = frozenset({"bsfp_child_followup_visit", "bsfp_pbwg_followup_visit"})
# In these forms `is_child_alive` is about the beneficiary; in the PBWG forms it is about her infant.
BANGLADESH_U5_BSFP_FORMS = frozenset({"bsfp_child_visit", "bsfp_child_followup_visit"})
BANGLADESH_MEDICAL_FORMS = frozenset(
    {
        "Child Medical Admission_2_u6",
        "medical_follow_up_u6",
        "wfp_coda_medical_visit_PBWG",
        "wfp_coda_medical_follow_up_visit_PBWG",
    }
)
BANGLADESH_NSEP_ADMISSION_FORMS = frozenset({"nsep_child_visit"})
BANGLADESH_NSEP_FOLLOWUP_FORMS = frozenset({"nsep_child_followup_visit"})
BANGLADESH_NSEP_ASSISTANCE_FORMS = frozenset({"nsep_child_visit_assistance", "nsep_child_followup_visit_assistance"})

BANGLADESH_ENTITY_TYPE_PREFIX = "bangladesh"
# Program to exclude in the data to push to dhis2
EXCLUDED_PROGRAMMES = [None, "", "Not Eligible", "OTP - Under 6"]


OLD_GUIDE_LINES_FORMS = [
    "Anthropometric visit child",
    "child_antropometric_followUp_otp",
    "child_antropometric_followUp_tsfp",
]
NEW_GUIDE_LINES_FORMS = [
    "Anthropometric visit child_2",
    "child_antropometric_followUp_otp_2",
    "child_antropometric_followUp_tsfp_2",
    "Anthropometric visit child_U6",
    "antropometric_followUp_otp_u6",
]

ACCOUNT_WITH_GUIDELINE = "South Sudan"

# Mapping of raw WHZ color values from forms to their standard full-word form
WHZ_COLOR_MAP = {"Y": "Yellow", "R": "Red", "G": "Green", "green": "Green", "yellow": "Yellow", "red": "Red"}

# ---------------------------------------------------------------------------
# Field extraction helpers
# ---------------------------------------------------------------------------


def _first_of(data, *keys):
    """Return the first non-None, non-empty value for the given *keys*."""
    for key in keys:
        val = data.get(key)
        if val is not None and val != "":
            return val
    return None


def _safe_int(val, default=0):
    try:
        return int(val)
    except (ValueError, TypeError):
        return default


def _safe_float(val, default=None):
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def extract_programme(data):
    """Extract the nutrition programme from form JSON.

    Replicates the logic of ``ETL.program_mapper`` but without mutating state.
    """
    if not data:
        return None

    # for field in ("programme", "_programme", "program", "programme_select_red", "overwrite_program"):
    for field in ("programme", "_programme", "program"):
        val = data.get(field)
        if val is not None:
            return val if val != "NONE" else ""

    program = data.get("program")
    if program is not None:
        if program == "NONE":
            prev = data.get("previous_discharge_program")
            if prev is not None:
                return prev
            return ""
        return program

    program2 = data.get("program_two")
    if program2 is not None and program2 != "NONE":
        return program2

    discharge = data.get("discharge_program")
    if discharge is not None and discharge != "NONE":
        return discharge

    new_prog = data.get("new_programme")
    if new_prog is not None and new_prog != "NONE":
        return new_prog
    return None


def extract_admission_type(data):
    """Extract admission type from form JSON."""
    raw = _first_of(
        data,
        "admission_type",
        "admission_type_red",
        "admission_TSFP",
        "admission_type_yellow",
        "_admission_type",
    )
    if raw is None:
        defaulter_type = data.get("_defaulter_admission_type")
        if defaulter_type not in (None, ""):
            raw = defaulter_type
    return _convert_admission_type(raw)


_ADMISSION_TYPE_MAP = {
    "referred_from_other_otp": "referred_from_otp_sam",
    "referred_from_tsfp": "referred_from_tsfp_mam",
    "referred_from_sc_itp": "referred_from_sc",
    "returned_from_sc": "referred_from_sc",
    "returnee": "returned_referral",
}


def _convert_admission_type(admission_type):
    """Normalize admission type values."""
    return _ADMISSION_TYPE_MAP.get(admission_type, admission_type)


def extract_admission_criteria(data):
    """Extract admission criteria from form JSON."""
    return _first_of(
        data,
        "Admission_choice",
        "admission_choice",
        "admission_criteria",
        "admission_criteria_yellow",
        "admission_criteria_red",
        "admission_criteria_red_no_oedema",
        "_admission_criteria",
    )


def extract_pbwg_admission_criteria(data):
    """Extract admission criteria from a PBWG admission form.

    PBWG forms may record the MUAC criteria as ``mother_muac``; it is normalized to ``muac``.
    """
    admission_criteria = extract_admission_criteria(data)
    return "muac" if admission_criteria == "mother_muac" else admission_criteria


def extract_exit_type(data):
    """Extract exit type from form JSON.

    Replicates the logic of ``ETL.exit_type``.
    """
    exit_type = None

    # new_programme set to NONE -> reason for not continuing
    if data.get("new_programme") == "NONE":
        exit_type = data.get("reason_for_not_continuing")

    # Transfer to TSFP
    elif (data.get("new_programme") == "TSFP" and data.get("transfer__int__") == "1") or data.get(
        "eligible_for_TSFP"
    ) == "1":
        exit_type = "transfer_to_tsfp"

    # Transfer to OTP
    elif (data.get("new_programme") == "OTP" and data.get("transfer__int__") == "1") or data.get(
        "eligible_for_OTP"
    ) == "1":
        exit_type = "transfer_to_otp"

    # Transfer flags (alternative field names)
    elif data.get("_transfer_to_tsfp") == "1" or data.get("transfer_from_otp__bool__") == "1":
        exit_type = "transfer_to_tsfp"
    elif data.get("_transfer_to_otp") == "1" or data.get("transfer_from_tsfp__bool__") == "1":
        exit_type = "transfer_to_otp"

    # Reason for not continuing (various field names)
    elif data.get("reason_for_not_continuing") not in (None, ""):
        exit_type = data["reason_for_not_continuing"]
    elif data.get("reasons_not_continuing") not in (None, ""):
        exit_type = data["reasons_not_continuing"]
    elif data.get("reason_not_continue") not in (None, ""):
        exit_type = data["reason_not_continue"]
    elif data.get("not_continue") not in (None, ""):
        exit_type = data["not_continue"]

    # Non-respondent
    elif data.get("non_respondent") == "1" or data.get("non_respondent__int__") == "1":
        exit_type = "non_respondent"

    # Cured (discharge note or green visits)
    elif (
        data.get("discharge_note") == "yes"
        or data.get("discharge_note__int__") == "1"
        or (data.get("_number_of_green_visits") is not None and _safe_int(data.get("_number_of_green_visits"), 0) > 1)
    ):
        exit_type = "cured"

    # Defaulter flag
    elif data.get("_defaulter") == "1":
        exit_type = "defaulter"

    # Cured (alternative flag)
    elif data.get("_cured") == "1":
        exit_type = "cured"

    return _convert_exit_type(exit_type)


def extract_bangladesh_exit_type(form_id, data):
    """Extract exit type from a Bangladesh anthropometric form.

    Bangladesh forms store the programme the beneficiary stays in (``_programme`` or ``programme``):
    ``NONE`` means the beneficiary leaves the programme. TSFP follow-up forms also set
    ``discharge_program`` to ``TSFP`` whenever the beneficiary leaves TSFP, including towards BSFP.
    Other exit signals are only read on those visits, so a calculated flag (green visits, non respondent)
    does not end a journey the health worker kept open. The answer to "not continuing" is always read:
    the BSFP child follow-up keeps its programme when the child does not continue.
    """
    programme = _first_of(data, "_programme", "programme")
    reason = _convert_exit_type(
        _first_of(data, "reason_not_continue", "reasons_not_continuing", "reason_for_not_continuing")
    )

    if programme != "NONE" and data.get("discharge_program") != "TSFP":
        return reason

    if programme == "BSFP":
        return "transfer_to_bsfp"
    if form_id in BANGLADESH_U5_BSFP_FORMS and data.get("is_child_alive") == "0":
        return "death"
    if data.get("confirm_discharge_tsfp__int__") == "1" or data.get("confirm_otp_referral") == "1":
        return "transfer_to_otp"
    if data.get("confirm_tsfp_referral") == "1":
        return "transfer_to_tsfp"
    if reason:
        return reason
    if data.get("_age_band") == "exit" or data.get("_infant_exit") == "1":
        return "age_limit"
    if data.get("discharge_note__int__") == "1" or data.get("_cured") == "1":
        return "cured"
    if data.get("non_respondent__int__") == "1" or data.get("non_respondent") == "1":
        return "non_respondent"
    if data.get("_defaulter") == "1":
        return "defaulter"
    return "other"


# The answers of the medical step confirming the referral of a child to SC
BANGLADESH_U5_SC_REFERRAL_FIELDS = ("confirm_referral_complications__bool__", "confirm_referral_medical_first__bool__")


def extract_bangladesh_referral(program_type, anthro_data, visit_data):
    """Where a Bangladesh beneficiary is referred to at a visit (`REFERRAL_TYPES`), None when not referred.

    A child is referred to SC when the referral is confirmed at the medical step of the visit (one of
    `BANGLADESH_U5_SC_REFERRAL_FIELDS` in one of the forms of `visit_data`), a woman to SC or PHC as answered at the
    anthropometric step (`anthro_data`).
    """
    if program_type == "U5":
        confirmed = any(data.get(field) == "1" for data in visit_data for field in BANGLADESH_U5_SC_REFERRAL_FIELDS)
        return REFERRAL_TO_SC if confirmed else None
    if program_type == "PLW":
        referral = anthro_data.get("sc_phc_otp_referral")
        return referral if referral in (REFERRAL_TO_SC, REFERRAL_TO_PHC) else None
    return None


def extract_bangladesh_visit_status(program_type, anthro_data, visit_data):
    """The status of a Bangladesh visit (`VISIT_STATUSES`), None when there is nothing to notice.

    The referral of the beneficiary (see `extract_bangladesh_referral`) first, else no weight gain as answered at the
    anthropometric step (weight loss in 2 visits or no weight gain in 3 visits).
    """
    referral = extract_bangladesh_referral(program_type, anthro_data, visit_data)
    if referral:
        return referral
    if anthro_data.get("weight_loss_2_visits_or_no_weight_gain_in_3_visits__int__") == "1":
        return NO_WEIGHT_GAIN
    return None


_EXIT_TYPE_MAP = {
    "dismissedduetocheating": "dismissed_due_to_cheating",
    "dismissal": "dismissed_due_to_cheating",
    "transferredout": "transferred_out",
    "voluntarywithdrawal": "voluntary_withdrawal",
    "voluntary": "voluntary_withdrawal",
}


def _convert_exit_type(exit_type):
    """Normalize exit type values."""
    return _EXIT_TYPE_MAP.get(exit_type, exit_type)


def extract_weight(data):
    """Extract weight from form data (kg)."""
    weight = data.get("weight_kgs")

    if weight == "":
        return None

    if weight not in (None, ""):
        return _safe_float(weight)
    prev_weight = data.get("previous_weight_kgs__decimal__")
    if prev_weight is not None:
        return _safe_float(prev_weight)
    return None


def extract_visit_date(submission):
    """Extract the best available date from a submission dict."""
    return submission.get("source_created_at") or submission.get("created_at")


def extract_form_visit_date(submission):
    """Extract the actual visit date entered in the form (``visit_date``).

    The day is stored at noon UTC so that it stays the same day in the local time zone.
    Falls back to ``extract_visit_date`` when the form has no valid visit date.
    """
    raw = (submission.get("json") or {}).get("visit_date")
    try:
        visit_day = datetime.strptime(str(raw)[:10], "%Y-%m-%d").replace(tzinfo=dt_timezone.utc).date()
    except (ValueError, TypeError):
        return extract_visit_date(submission)
    return datetime.combine(visit_day, time(12, 0), tzinfo=dt_timezone.utc)


def extract_muac(data):
    """Extract MUAC measurement from form data."""
    return _first_of(data, "muac", "muac_size", "mother_muac")


def extract_visit_entry_point(submission):
    """Extract the entry point for a beneficiary to know if she/he has been refered from community health worker."""
    return (
        submission.get("who_referred_green")
        or submission.get("entry_point")
        or submission.get("who_referred_severe")
        or submission.get("_who_referred")
    )


def extract_whz_color(data):
    """Extract WHZ color from form data and normalize to full word."""
    raw = _first_of(data, "_Xwhz_color", "_Xfinal_color_result", "_status")
    return WHZ_COLOR_MAP.get(raw, raw)


def is_oedema_visit(data):
    """Check if the visit has oedema as criteria from form data."""
    return int(extract_admission_criteria(data) == "oedema")


def calculate_birth_date(data):
    """Calculate birth date from form data fields.

    Tries ``actual_birthday__date__`` first, then falls back to computing
    from ``age_entry`` + ``age__int__`` + ``registration_date``.
    """
    actual = data.get("actual_birthday__date__")
    if actual not in (None, ""):
        try:
            return datetime.strptime(actual[:10], "%Y-%m-%d").replace(tzinfo=dt_timezone.utc).date()
        except (ValueError, TypeError):
            pass

    age_entry = data.get("age_entry")
    age = data.get("age__int__")
    registration_date = data.get("registration_date")

    if age_entry in (None, "") or age in (None, "") or registration_date in (None, ""):
        return None

    try:
        beneficiary_age = int(age)
        registered_at = datetime.strptime(registration_date[:10], "%Y-%m-%d").replace(tzinfo=dt_timezone.utc).date()
        if age_entry == "years":
            return registered_at - relativedelta(years=beneficiary_age)
        if age_entry == "months":
            return registered_at - relativedelta(months=beneficiary_age)
    except (ValueError, TypeError):
        pass

    return None


def extract_gender(data):
    """Extract and normalize gender from form data."""
    raw = data.get("gender", data.get("_gender"))
    if raw in ("F", "Female"):
        return "Female"
    if raw in ("M", "Male"):
        return "Male"
    return raw


def extract_guidelines(submission):
    """Extract U5 Guidelines.
    Returns 'NEW' for the forms in NEW_GUIDE_LINES_FORMS,
    'OLD' for forms in OLD_GUIDE_LINES_FORMS,
    otherwise defaults to the value stored in the field 'guidelines' from submission json."""
    form_id = submission.get("form__form_id")
    data = submission.get("json")
    if form_id in NEW_GUIDE_LINES_FORMS:
        return "NEW"
    if form_id in OLD_GUIDE_LINES_FORMS:
        return "OLD"
    return data.get("guidelines", "OLD")


def extract_pbwg_physiology(data):
    """Extract PBWG physiology status (pregnant or breastfeeding)."""

    def normalize(value):
        return (value or "").strip().lower()

    is_pregnant = normalize(data.get("is_pregnant"))
    pregnant = normalize(data.get("pregnant"))
    lactating = normalize(data.get("luctating") or data.get("lactating"))
    physiology = normalize(data.get("physiology_status") or data.get("woman_status") or data.get("status_of_woman"))

    if "yes" in (is_pregnant, pregnant) or physiology == "pregnant":
        return "pregnant"

    if is_pregnant != "yes" and (lactating == "yes" or physiology == "breastfeeding"):
        return "breastfeeding"

    return None


# ---------------------------------------------------------------------------
# Assistance / Step extraction
# ---------------------------------------------------------------------------
def extract_assistance(data, is_bangladesh=False):
    """Extract all assistance items from form data.

    Returns a list of dicts with keys: type, quantity, ration_size.
    Replicates the logic of ``ETL.map_assistance_step``.
    """
    items = []

    # --- Non-food items ---
    if data.get("net_given") == "yes" or data.get("net_given__bool__") == "1" or data.get("_net") == "1":
        items.append({"type": "Mosquito Net", "quantity": 1})

    if data.get("soap_given") == "yes" or data.get("soap_given__bool__") == "1" or data.get("_soap") == "1":
        items.append({"type": "Soap", "quantity": 1})

    if data.get("ors_given") in ("Yes", "yes"):
        items.append({"type": "ORS", "quantity": 1})

    if is_bangladesh:
        from plugins.wfp.management.commands.bangladesh.assistance import extract_bangladesh_assistance

        items.extend(extract_bangladesh_assistance(data))

    # --- Medicines ---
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

    if data.get("ab_given") == "1":
        items.append({"type": "albendazole", "quantity": 1})

    if data.get("measles_vacc") == "1":
        items.append({"type": "Measles vaccination", "quantity": 1})

    if data.get("art_given") == "1":
        items.append({"type": "ART", "quantity": 1})

    anti_helminth = data.get("anti_helminth_given")
    if anti_helminth not in (None, ""):
        items.append({"type": anti_helminth, "quantity": 1})

    # --- Rations ---
    items.extend(_extract_rations(data))

    return [item for item in items if item.get("type") and item["type"] != ""]


def _extract_rations(data):
    """Extract ration / food assistance from form data."""
    items = []

    # Primary ration fields (ration_to_distribute / ration)
    if data.get("ration_to_distribute") is not None or data.get("ration") is not None:
        quantity = _safe_float(data.get("quantity"), 0)
        if data.get("_total_number_of_sachets") not in (None, ""):
            quantity = _safe_float(data["_total_number_of_sachets"], 0)
        elif data.get("_csb_packets") is not None:
            quantity = _safe_float(data["_csb_packets"], 0)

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
            quantity = _safe_float(data["_total_number_of_sachets"], 0)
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
            quantity = _safe_float(data["_total_number_of_sachets"], 0)
        items.append(
            {
                "type": data["ration_type_otp"],
                "quantity": quantity,
            }
        )
    # Generic ration type (ration_type field or others not handled above)
    elif any(data.get(f) not in (None, "") for f in ("ration_type", "ration", "ration_type_tsfp", "ration_type_otp")):
        ration_type = data.get("ration_type") or data.get("ration") or ""
        quantity = 0
        ration_size = ""

        if ration_type in ("csb", "csb1", "csb2"):
            quantity = _safe_float(data.get("_csb_packets"), data.get("_total_number_of_sachets", 0))
        elif ration_type == "lndf":
            quantity = _safe_float(data.get("_lndf_kgs"), 0)
        elif _get_ration_type_any(data) == "cbt":
            ration_size = data.get("ration_size") or data.get("ration_limit")
        elif ration_type in ("rusf", "rutf"):
            sachets = data.get("_total_number_of_sachets")
            sachets_rutf = data.get("_total_number_of_sachets_rutf")
            if sachets in ("", ".") or (sachets_rutf is not None and sachets_rutf in ("", ".")):
                quantity = 0
            else:
                quantity = _safe_float(sachets or sachets_rutf, 0)

        if ration_type:
            items.append(
                {
                    "type": ration_type,
                    "quantity": quantity,
                    "ration_size": ration_size or None,
                }
            )

    return items


def _get_ration_type_any(data):
    """Get ration type from any of the possible fields."""
    return data.get("ration_type_tsfp") or data.get("ration") or data.get("ration_type") or data.get("ration_type_otp")


# ---------------------------------------------------------------------------
# Weight computation
# ---------------------------------------------------------------------------
def compute_weight_gain(initial_weight, current_weight, duration_days):
    """Compute weight gain/loss metrics.

    Both gain and loss are expressed in **g/kg/day**, the standard
    nutrition metric for assessing recovery in malnourished children.

    Formula: abs(weight_diff_grams) / (initial_weight_kg * duration_days)

    Returns (weight_gain, weight_loss) where exactly one of the two is
    non-zero.  Both are >= 0.
    """
    if not initial_weight or not current_weight:
        return None, None

    initial = float(initial_weight)
    current = float(current_weight)

    if initial <= 0 or duration_days <= 0:
        return 0.0, 0.0

    diff_grams = round((current - initial) * 1000, 4)
    rate = round(abs(diff_grams) / (initial * float(duration_days)), 4)

    if diff_grams >= 0:
        return rate, 0.0
    return 0.0, rate


# ---------------------------------------------------------------------------
# Defaulter detection helpers
# ---------------------------------------------------------------------------


def _extract_next_visit_info(data):
    """Extract next visit date and interval from an assistance form."""
    next_visit_date = _first_of(
        data,
        "next_visit__date__",
        "new_next_visit__date__",
        "next_visit_date__date__",
    )

    next_visit_days = _first_of(data, "next_visit_days", "number_of_days__int__")
    interval_days_fields = [
        "next_visit_days",
        "number_of_days__int__",
        "OTP_next_visit",
        "TSFP_next_visit",
        "tsfp_next_visit",
        "otp_next_visit",
    ]
    next_visit_days = None
    for field in interval_days_fields:
        val = data.get(field)
        if val not in (None, "", "--"):
            next_visit_days = val

            break
    return next_visit_date, _safe_int(next_visit_days, 0)


def _to_date(dt):
    """Convert datetime or date to date."""
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.date()
    return dt


def _format_date(dt):
    """Format a datetime/date as a ``YYYY-MM-DD`` string, or *None*."""
    if dt is None:
        return None
    if isinstance(dt, (datetime, date)):
        return dt.strftime("%Y-%m-%d")
    return str(dt)[:10]


# ---------------------------------------------------------------------------
# Main ETL class
# ---------------------------------------------------------------------------
class ETL:
    """ETL processor for South Sudan Under-5 children, version 2.

    Improvements over v1
    --------------------
    * Supports an unlimited number of journeys per beneficiary.
    * Correctly tracks initial/discharge weight **per journey**.
    * Never mutates source (Instance.json) data.
    * Detects defaulters as journey-ending events.
    * Journey boundaries are determined by admission forms, with
      post-transfer continuation handled via ``transfer_info``.
    """

    def __init__(self, entity_type=None):
        self.entity_type = entity_type

    def _is_bangladesh(self):
        return bool(self.entity_type) and self.entity_type.startswith(BANGLADESH_ENTITY_TYPE_PREFIX)

    @property
    def admission_forms(self):
        return (
            ADMISSION_FORMS | BANGLADESH_BSFP_FORMS | BANGLADESH_NSEP_ADMISSION_FORMS
            if self._is_bangladesh()
            else ADMISSION_FORMS
        )

    @property
    def assistance_forms(self):
        return (
            ASSISTANCE_FORMS | BANGLADESH_BSFP_FORMS | BANGLADESH_MEDICAL_FORMS | BANGLADESH_NSEP_ASSISTANCE_FORMS
            if self._is_bangladesh()
            else ASSISTANCE_FORMS
        )

    @property
    def all_anthropometric_forms(self):
        return (
            ALL_ANTHROPOMETRIC_FORMS
            | BANGLADESH_BSFP_FORMS
            | BANGLADESH_BSFP_FOLLOWUP_FORMS
            | BANGLADESH_NSEP_ADMISSION_FORMS
            | BANGLADESH_NSEP_FOLLOWUP_FORMS
            if self._is_bangladesh()
            else ALL_ANTHROPOMETRIC_FORMS
        )

    def _extract_exit_type(self, submission):
        data = submission.get("json", {})
        if self._is_bangladesh():
            return extract_bangladesh_exit_type(submission.get("form__form_id"), data)
        return extract_exit_type(data)

    @staticmethod
    def _extract_admission_criteria(program_type, data):
        if program_type == "PLW":
            return extract_pbwg_admission_criteria(data)
        return extract_admission_criteria(data)

    def _extract_visit_status(self, program_type, anthro_data, submissions):
        if self._is_bangladesh():
            visit_data = [sub.get("json", {}) for sub in submissions]
            return extract_bangladesh_visit_status(program_type, anthro_data, visit_data)
        return None

    def _extract_planned_visit_date(self, submissions):
        """The next visit planned at a visit: `new_next_visit__date__` of its last form answering it, else None.

        Set by the assistance forms, but also by some anthropometric and medical forms. The date of the answer is
        kept as answered (e.g. "2026-03-19" of "2026-03-19T00:00:00.000+01:00"), whatever its timezone.
        """
        for sub in reversed(submissions):
            next_visit_date = sub.get("json", {}).get("new_next_visit__date__")
            if next_visit_date in (None, ""):
                continue
            try:
                return date.fromisoformat(str(next_visit_date)[:10])
            except ValueError:
                return None
        return None

    def _extract_visit_date(self, submission):
        if self._is_bangladesh():
            return extract_form_visit_date(submission)
        return extract_visit_date(submission)

    def delete_beneficiaries(self, account_id):
        deleted_count, deleted = Beneficiary.objects.filter(account=account_id).delete()
        MonthlyStatistics.objects.filter(account=account_id).delete()
        ScreeningData.objects.filter(account=account_id).delete()
        Dhis2SyncResults.objects.filter(account=account_id).delete()

        if deleted_count > 0:
            summary = {
                "beneficiaries": deleted.get("wfp.Beneficiary", 0),
                "journeys": deleted.get("wfp.Journey", 0),
                "visits": deleted.get("wfp.Visit", 0),
                "steps": deleted.get("wfp.Step", 0),
            }
            logger.warning("Cleanup complete %d items. Removed: %s", deleted_count, summary)
        else:
            logger.info("No beneficiaries found to delete.")

    def get_account(self):
        entity_type = EntityType.objects.select_related("account").filter(code=self.entity_type).first()
        return entity_type.account if entity_type else None

    def get_updated_data(self, updated_at=None):
        entities = Instance.objects.filter(entity__entity_type__code=self.entity_type)
        if updated_at is not None:
            entities = entities.filter(updated_at__gte=updated_at)
        return entities

    def get_updated_entity_ids(self, updated_at=None):
        entities = self.get_updated_data(updated_at)
        return entities.distinct().values_list("entity_id", flat=True).order_by("entity_id")

    @staticmethod
    def _retrieve_submissions(entity_type_code, entity_ids, page_size=5000, page_number=1):
        """Retrieve Instance records for the given entity type,
           paginated by entity_id batches to avoid memory overhead.
        Returns a (queryset, page_object) tuple.
        """
        entity_ids = sorted(list(entity_ids))
        paginator = Paginator(entity_ids, page_size)

        current_page = paginator.get_page(page_number)
        current_page_entity_ids = current_page.object_list

        query_set = (
            Instance.objects.filter(
                entity__entity_type__code=entity_type_code,
                json__isnull=False,
                form__isnull=False,
            )
            .exclude(deleted=True)
            .exclude(entity__deleted_at__isnull=False)
        )
        if current_page_entity_ids is not None:
            query_set = query_set.filter(entity_id__in=current_page_entity_ids)

        query_set = query_set.values(
            "id",
            "entity_id",
            "json",
            "form__form_id",
            "org_unit_id",
            "source_created_at",
            "created_at",
        ).order_by("entity_id", "source_created_at", "created_at")
        return query_set, current_page

    # ------------------------------------------------------------------
    # Entity processing
    # ------------------------------------------------------------------
    def _process_entity(self, program_type, entity_id, submissions, account, existing_entity_ids):
        """Process all submissions for a single entity.

        Returns ``(beneficiary_or_None, journeys, visits, steps)`` where
        ``beneficiary_or_None`` is a **new** (unsaved) ``Beneficiary``
        instance when the entity was not previously known, or ``None``
        when the entity already had a record.

        Returns ``None`` (single value) when the entity should be skipped
        entirely (invalid data, no journeys, etc.).
        """
        beneficiary_info = self._extract_beneficiary_info(submissions)
        guidelines = None
        if account.name == ACCOUNT_WITH_GUIDELINE:
            guidelines = beneficiary_info.get("guidelines")

        if not self._is_valid_beneficiary(beneficiary_info):
            return None

        is_new = entity_id not in existing_entity_ids
        if is_new:
            beneficiary = Beneficiary(
                entity_id=entity_id,
                gender=beneficiary_info["gender"],
                birth_date=beneficiary_info["birth_date"],
                account=account,
                guidelines=guidelines,
            )
        else:
            beneficiary = Beneficiary.objects.filter(entity_id=entity_id).first()
            if beneficiary is None:
                return None

        journey_groups = self._split_into_journeys(submissions)
        if not journey_groups:
            return None

        all_journeys = []
        all_visits = []
        all_steps = []

        # transfer_info carries context from a journey that ended with a
        # transfer to the next journey group (which may lack an explicit
        # admission form).
        transfer_info = None

        for journey_subs in journey_groups:
            result = self._process_journey(program_type, journey_subs, beneficiary, transfer_info)
            transfer_info = None  # consumed

            if result is None:
                continue

            journey, visits, steps = result
            all_journeys.append(journey)
            all_visits.extend(visits)
            all_steps.extend(steps)

            # If this journey ended with a transfer, prepare info for the
            # next journey group.
            if journey.exit_type in ("transfer_to_tsfp", "transfer_to_otp", "transfer_to_bsfp"):
                transfer_info = self._build_transfer_info(journey)

        if not all_journeys:
            return None

        # Require the first journey to have a nutrition programme.
        if all_journeys[0].nutrition_programme is None:
            return None

        new_beneficiary = beneficiary if is_new else None
        return new_beneficiary, all_journeys, all_visits, all_steps

    # ------------------------------------------------------------------
    # Beneficiary info
    # ------------------------------------------------------------------
    @staticmethod
    def _extract_beneficiary_info(submissions):
        """Scan all submissions and keep the latest valid values."""
        info = {
            "gender": None,
            "birth_date": None,
            "guidelines": None,
            "physiology": None,
        }
        for sub in submissions:
            data = sub.get("json")
            if not data:
                continue

            gender = extract_gender(data)
            physiology = extract_pbwg_physiology(data)

            if physiology:
                info["physiology"] = physiology
                info["gender"] = None
            elif gender in ("Male", "Female"):
                info["gender"] = gender
                info["guidelines"] = extract_guidelines(sub)
            birth_date = calculate_birth_date(data)
            if birth_date is not None:
                info["birth_date"] = birth_date
        return info

    @staticmethod
    def _is_valid_beneficiary(info):
        return info["birth_date"] is not None and (
            info["gender"] in ("Male", "Female") or info["physiology"] in ("pregnant", "breastfeeding", None)
        )

    # ------------------------------------------------------------------
    # Journey splitting
    # ------------------------------------------------------------------
    def _split_into_journeys(self, submissions):
        """Split an entity's submissions into journey groups.

        Rules
        -----
        * A form in ``JOURNEY_STARTING_FORMS`` (admission-only forms)
          **always** starts a new journey group.
        * After an exit event is detected in the current group, the next
          anthropometric form (even if it is a followup-type form like
          BSFP) starts a new journey group.  This handles transfers where
          the post-transfer programme uses a form that doubles as
          followup.
        * Only groups containing at least one admission form (or any
          anthropometric form if ``transfer_info`` will fill in the gap)
          are kept.
        """
        journeys = []
        current = []
        current_has_exit = False

        for sub in submissions:
            form_id = sub.get("form__form_id")

            should_split = False

            # Admission-only form always starts a new journey.
            if (
                form_id in JOURNEY_STARTING_FORMS
                and current
                or (form_id in self.all_anthropometric_forms and current_has_exit and current)
            ):
                should_split = True

            if should_split:
                journeys.append(current)
                current = []
                current_has_exit = False

            current.append(sub)

            # Detect exit events so we know to split on the next
            # anthropometric form.
            if form_id in self.all_anthropometric_forms:
                et = self._extract_exit_type(sub)
                if et is not None and et != "":
                    current_has_exit = True

        if current:
            journeys.append(current)

        # Keep groups that have at least one anthropometric form (they
        # will have either an explicit admission or will be handled via
        # transfer_info).
        return [j for j in journeys if any(s.get("form__form_id") in self.all_anthropometric_forms for s in j)]

    # ------------------------------------------------------------------
    # Journey processing
    # ------------------------------------------------------------------

    def _process_journey(self, program_type, submissions, beneficiary, transfer_info=None):
        """Build a Journey and its Visits / Steps from a group of submissions.

        Parameters
        ----------
        submissions : list[dict]
            Submission dicts forming this journey.
        beneficiary : Beneficiary
            Parent beneficiary (saved or unsaved).
        transfer_info : dict, optional
            If this journey follows a transfer, provides programme,
            admission_type, admission_criteria, start_date, and
            initial_weight from the preceding journey.

        Returns ``(Journey, [Visit], [Step])`` or ``None``.
        """
        # --- Locate the admission form (or use transfer info) -----------
        admission_sub = None
        admission_data = None
        for sub in submissions:
            if sub.get("form__form_id") in self.admission_forms:
                admission_sub = sub
                admission_data = sub.get("json", {})
                break

        if admission_data is None and transfer_info is None:
            # No admission and no transfer context — cannot create journey.
            return None

        if admission_data is not None:
            programme = extract_programme(admission_data)
            physiology_status = extract_pbwg_physiology(admission_data)
            admission_type = extract_admission_type(admission_data)
            admission_criteria = self._extract_admission_criteria(program_type, admission_data)
            start_date = self._extract_visit_date(admission_sub)
            initial_weight = extract_weight(admission_data)
            instance_id = admission_sub["id"]
        else:
            # Post-transfer journey without an explicit admission form.
            programme = transfer_info["nutrition_programme"]
            physiology_status = transfer_info["physiology_status"]
            admission_type = transfer_info["admission_type"]
            admission_criteria = transfer_info.get("admission_criteria")
            start_date = transfer_info.get("start_date")
            initial_weight = transfer_info.get("initial_weight")
            instance_id = submissions[0]["id"] if submissions else None

        # --- Walk through all submissions to detect exit & final weight --
        exit_type = None
        end_date = None
        discharge_weight = initial_weight
        last_visit_date = start_date

        for sub in submissions:
            data = sub.get("json", {})
            form_id = sub.get("form__form_id")

            w = extract_weight(data)
            if w is not None:
                discharge_weight = w

            vd = self._extract_visit_date(sub)
            if vd is not None:
                last_visit_date = vd

            if form_id in self.all_anthropometric_forms:
                et = self._extract_exit_type(sub)
                if et is not None and et != "":
                    exit_type = et
                    end_date = vd

        # --- Defaulter detection (from assistance forms) ----------------
        if exit_type is None:
            defaulter_date = self._check_defaulter(submissions)
            if defaulter_date is not None:
                exit_type = "defaulter"
                end_date = defaulter_date

        # --- Weight & duration ------------------------------------------
        duration = None
        weight_gain = None
        weight_loss = None
        effective_end = end_date or last_visit_date

        start_d = _to_date(start_date)
        end_d = _to_date(effective_end)

        if start_d and end_d:
            try:
                duration = (end_d - start_d).days
            except TypeError:
                duration = None

        # Weight gain only computed for cured and certain transfer exits.
        if exit_type in ("cured", "transfer_to_tsfp") and duration is not None:
            weight_gain, weight_loss = compute_weight_gain(initial_weight, discharge_weight, duration)

        # --- Create Journey object --------------------------------------
        journey = Journey(
            beneficiary=beneficiary,
            programme_type=program_type,
            physiology_status=physiology_status,
            nutrition_programme=programme,
            admission_type=admission_type,
            admission_criteria=admission_criteria,
            muac_size=extract_muac(admission_data) if admission_data else None,
            whz_score=(admission_data.get("whz_score") if admission_data else None),
            initial_weight=initial_weight,
            discharge_weight=(discharge_weight if exit_type in ("cured", "transfer_to_tsfp") else None),
            weight_gain=weight_gain,
            weight_loss=weight_loss,
            start_date=_format_date(start_date),
            end_date=_format_date(end_date) if exit_type else None,
            duration=duration if exit_type else None,
            exit_type=exit_type,
            instance_id=instance_id,
        )

        # --- Build Visits & Steps ---------------------------------------
        visit_groups = self._group_into_visits(submissions)
        visits = []
        steps = []

        # Bangladesh numbers visits from 1, the other countries from 0.
        first_visit_number = 1 if self._is_bangladesh() else 0
        for visit_num, visit_subs in enumerate(visit_groups, start=first_visit_number):
            visit_result = self._process_visit(visit_subs, journey, visit_num)
            if visit_result is None:
                continue
            visit, visit_steps = visit_result
            visits.append(visit)
            steps.extend(visit_steps)

        if not visits:
            return None

        return journey, visits, steps

    # ------------------------------------------------------------------
    # Transfer info
    # ------------------------------------------------------------------

    @staticmethod
    def _build_transfer_info(journey):
        """Prepare context for a post-transfer journey."""
        if journey.exit_type == "transfer_to_tsfp":
            programme = "TSFP"
            admission_type = "referred_from_otp_sam"
        elif journey.exit_type == "transfer_to_otp":
            programme = "OTP"
            admission_type = "referred_from_tsfp_mam"
        elif journey.exit_type == "transfer_to_bsfp":
            programme = "BSFP"
            if journey.nutrition_programme == "OTP":
                admission_type = "referred_from_otp_sam"
            elif journey.nutrition_programme == "TSFP":
                admission_type = "referred_from_tsfp_mam"
            else:
                admission_type = "referred_from_otp_sam"
        else:
            return None

        if journey.nutrition_programme == "BSFP":
            admission_type = "referred_from_BSFP"

        return {
            "nutrition_programme": programme,
            "physiology_status": journey.physiology_status,
            "admission_type": admission_type,
            "admission_criteria": journey.admission_criteria,
            "start_date": journey.end_date,
            "initial_weight": journey.discharge_weight or journey.initial_weight,
        }

    # ------------------------------------------------------------------
    # Defaulter detection
    # ------------------------------------------------------------------

    def _check_defaulter(self, submissions):
        """Check whether the entity defaulted during this journey.

        Looks at the **last** assistance form.  If its scheduled next
        visit date (+ buffer days) has passed and there is no subsequent
        anthropometric visit, the entity is considered a defaulter.

        Returns the estimated default date, or ``None``.
        """
        # Walk backwards to find the last assistance form with next-visit info.
        last_assistance_idx = None
        last_assistance_data = None

        for idx in range(len(submissions) - 1, -1, -1):
            sub = submissions[idx]
            form_id = sub.get("form__form_id")
            if form_id in self.assistance_forms:
                data = sub.get("json", {})
                nv_date, _ = _extract_next_visit_info(data)
                if nv_date:
                    last_assistance_idx = idx
                    last_assistance_data = data
                    break

        if last_assistance_data is None:
            return None

        next_visit_date_str, next_visit_days = _extract_next_visit_info(last_assistance_data)
        if not next_visit_date_str:
            return None

        try:
            next_visit_date = (
                datetime.strptime(next_visit_date_str[:10], "%Y-%m-%d").replace(tzinfo=dt_timezone.utc).date()
            )
        except (ValueError, TypeError):
            return None

        # Deadline = next visit date + interval (default 14 days).
        buffer_days = next_visit_days if next_visit_days > 0 else 14
        deadline = next_visit_date + timedelta(days=buffer_days)

        today = timezone.now().date()
        if today <= deadline:
            return None

        # Check if there is any anthropometric form AFTER this assistance form.
        has_later_anthro = any(
            submissions[i].get("form__form_id") in self.all_anthropometric_forms
            for i in range(last_assistance_idx + 1, len(submissions))
        )

        if has_later_anthro:
            return None

        return deadline

    # ------------------------------------------------------------------
    # Visit grouping
    # ------------------------------------------------------------------

    def _group_into_visits(self, submissions):
        """Group a journey's submissions into visit groups.

        Each anthropometric form anchors a new visit.  Non-anthropometric
        forms are attached to the most recent (preceding) anthropometric
        form's visit group.
        """
        visits = []
        current = []

        for sub in submissions:
            form_id = sub.get("form__form_id")
            if form_id in self.all_anthropometric_forms and current:
                visits.append(current)
                current = []
            current.append(sub)

        if current:
            visits.append(current)

        # Only keep groups that actually contain an anthropometric form.
        return [v for v in visits if any(s.get("form__form_id") in self.all_anthropometric_forms for s in v)]

    # ------------------------------------------------------------------
    # Visit processing
    # ------------------------------------------------------------------

    def _process_visit(self, submissions, journey, visit_number):
        """Create a Visit and its Steps from a visit group.

        Returns ``(Visit, [Step])`` or ``None``.
        """
        anthro_sub = None
        anthro_data = None
        for sub in submissions:
            if sub.get("form__form_id") in self.all_anthropometric_forms:
                anthro_sub = sub
                anthro_data = sub.get("json", {})
                break

        if anthro_sub is None:
            return None

        visit = Visit(
            journey=journey,
            date=self._extract_visit_date(anthro_sub),
            number=visit_number,
            muac_size=extract_muac(anthro_data),
            whz_color=extract_whz_color(anthro_data),
            oedema=is_oedema_visit(anthro_data),
            org_unit_id=anthro_sub.get("org_unit_id"),
            instance_id=anthro_sub["id"],
            entry_point=extract_visit_entry_point(anthro_data),
            status=self._extract_visit_status(journey.programme_type, anthro_data, submissions),
            next_visit_date=self._extract_planned_visit_date(submissions),
        )

        steps = []
        for sub in submissions:
            data = sub.get("json", {})
            assistances = extract_assistance(data, is_bangladesh=self._is_bangladesh())
            for assistance in assistances:
                step = Step(
                    visit=visit,
                    assistance_type=assistance["type"],
                    quantity_given=_safe_float(assistance.get("quantity"), 0) or 0,
                    ration_size=assistance.get("ration_size"),
                    instance_id=sub["id"],
                )
                steps.append(step)

        return visit, steps

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    @staticmethod
    def _save_all(beneficiaries, journeys, visits, steps, account, last_entity_id, task):
        """Bulk-save all ETL objects.

        Objects are saved in dependency order (Beneficiary -> Journey ->
        Visit -> Step) so that foreign-key IDs are available at each
        stage (PostgreSQL ``bulk_create`` sets PKs on the returned
        objects).
        """
        task.save()
        try:
            with transaction.atomic():
                Beneficiary.objects.bulk_create(beneficiaries)
                Journey.objects.bulk_create(journeys)
                Visit.objects.bulk_create(visits)
                Step.objects.bulk_create(steps)
                status = "SUCCESS"
                logger.info(
                    f"Saved: {len(beneficiaries)} beneficiaries, "
                    f"{len(journeys)} journeys, "
                    f"{len(visits)} visits, "
                    f"{len(steps)} steps"
                )
        except Exception as err:
            sentry_sdk.capture_exception(err)
            task.result = {
                "message": str(err),
                "error": traceback.format_exc(),
            }
            status = "ERRORED"
            logger.error(f"Error saving ETL data: {err}", exc_info=True)
            TaskLog.objects.create(
                task=task,
                message=f"{err} for {account} on beneficiary {last_entity_id}",
            )
        task.status = status
        task.save()

    # --------------------------------------------------------------------------------------------------------
    # Aggregating beneficiary journeys data by org unit and period(month and year extracted from visite date)
    # --------------------------------------------------------------------------------------------------------
    @staticmethod
    def _retrieve_aggregated_journeys_data(account, program_type, org_units, page_size=5000, page_number=1):
        paginator = Paginator(org_units, page_size)
        current_page = paginator.get_page(page_number)
        current_page_org_units = current_page.object_list

        queryset = Visit.objects.filter(
            date__isnull=False,
            journey__programme_type=program_type,
            journey__beneficiary__account=account,
        ).select_related("journey", "org_unit")

        queryset = queryset.annotate(
            year=ExtractYear("date"),
            month=ExtractMonth("date"),
            muac_numeric=Cast("muac_size", output_field=FloatField()),
            dhis2_id=F("org_unit__source_ref"),
            nutrition_programme=F("journey__nutrition_programme"),
            programme_type=F("journey__programme_type"),
        ).annotate(
            period=Concat(
                F("year"),
                Func(
                    Cast(F("month"), CharField()),
                    Value(2),
                    Value("0"),
                    function="LPAD",
                ),
                output_field=CharField(),
            )
        )
        if current_page_org_units:
            queryset = queryset.filter(reduce(or_, current_page_org_units))

        # Fields for Group By
        fields = [
            "period",
            "org_unit_id",
            "dhis2_id",
            "programme_type",
            "nutrition_programme",
            "year",
            "month",
        ]

        if program_type == "U5":
            queryset = queryset.annotate(
                gender=F("journey__beneficiary__gender"),
            )
            fields.append("gender")

        elif program_type == "PLW":
            queryset = queryset.annotate(
                physiology_status=F("journey__physiology_status"),
            )
            fields.append("physiology_status")

        queryset = (
            queryset.values(*fields)
            .annotate(
                muac_under_11_5=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__programme_type="U5", muac_numeric__lt=11.5),
                    distinct=True,
                ),
                muac_11_5_12_4=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__programme_type="U5", muac_numeric__range=(11.5, 12.4)),
                    distinct=True,
                ),
                muac_above_12_5=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__programme_type="U5", muac_numeric__gte=12.5),
                    distinct=True,
                ),
                muac_under_23=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__programme_type="PLW", muac_numeric__lt=23),
                    distinct=True,
                ),
                muac_above_23=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__programme_type="PLW", muac_numeric__gte=23),
                    distinct=True,
                ),
                whz_score_2=Count(
                    "journey__beneficiary_id",
                    filter=Q(whz_color="Green"),
                    distinct=True,
                ),
                whz_score_3=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__programme_type="U5", whz_color="Red"),
                    distinct=True,
                ),
                whz_score_3_2=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__programme_type="U5", whz_color="Yellow"),
                    distinct=True,
                ),
                oedema_cases=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__programme_type="U5", oedema=1),
                    distinct=True,
                ),
                community_health_worker_muac_under_11_5=Count(
                    "journey__beneficiary_id",
                    filter=Q(
                        entry_point="community_health_worker", journey__programme_type="U5", muac_numeric__lt=11.5
                    ),
                    distinct=True,
                ),
                community_health_worker_muac_11_5_12_4=Count(
                    "journey__beneficiary_id",
                    filter=Q(
                        entry_point="community_health_worker",
                        journey__programme_type="U5",
                        muac_numeric__range=(11.5, 12.4),
                    ),
                    distinct=True,
                ),
                community_health_worker_oedema=Count(
                    "journey__beneficiary_id",
                    filter=Q(entry_point="community_health_worker", journey__programme_type="U5", oedema=1),
                    distinct=True,
                ),
                community_health_worker_muac_under_23=Count(
                    "journey__beneficiary_id",
                    filter=Q(entry_point="community_health_worker", journey__programme_type="PLW", muac_numeric__lt=23),
                    distinct=True,
                ),
                community_health_worker_muac_above_23=Count(
                    "journey__beneficiary_id",
                    filter=Q(
                        entry_point="community_health_worker", journey__programme_type="PLW", muac_numeric__gte=23
                    ),
                    distinct=True,
                ),
                admission_type_new_case=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__admission_type="new_case"),
                    distinct=True,
                ),
                admission_type_relapse=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__admission_type="relapse"),
                    distinct=True,
                ),
                admission_type_returned_defaulter=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__admission_type="returned_defaulter"),
                    distinct=True,
                ),
                admission_type_returned_referral=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__admission_type="returned_referral"),
                    distinct=True,
                ),
                admission_type_transfer_from_other_tsfp=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__admission_type="transfer_from_other_tsfp"),
                    distinct=True,
                ),
                admission_type_admission_sc_itp_otp=Count(
                    "journey__beneficiary_id",
                    filter=Q(
                        journey__admission_type__in=[
                            "referred_from_sc",
                            "referred_from_otp_sam",
                        ]
                    ),
                    distinct=True,
                ),
                admission_type_transfer_sc_itp_otp=Count(
                    "journey__beneficiary_id",
                    filter=Q(
                        journey__exit_type__in=[
                            "transfer_to_sc_itp",
                            "transferred_to_otp",
                        ]
                    ),
                    distinct=True,
                ),
                exit_type_transfer_in_from_other_tsfp=Count(
                    "journey__beneficiary_id",
                    filter=Q(
                        journey__exit_type__in=[
                            "transfer_from_other_tsfp",
                            "transfer_to_tsfp",
                        ]
                    ),
                    distinct=True,
                ),
                exit_type_cured=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__exit_type="cured"),
                    distinct=True,
                ),
                exit_type_death=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__exit_type="death"),
                    distinct=True,
                ),
                exit_type_defaulter=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__exit_type="defaulter"),
                    distinct=True,
                ),
                exit_type_non_respondent=Count(
                    "journey__beneficiary_id",
                    filter=Q(journey__exit_type="non_respondent"),
                    distinct=True,
                ),
                total_beneficiaries=Count("journey__beneficiary_id", distinct=True),
                number_visits=Count("id", distinct=True),
            )
            .order_by("org_unit_id")
        )
        return queryset, current_page

    # ------------------------------------------------------------------
    # Recording aggregated monthly data by org unit and program type (U5 or PLW)
    # ------------------------------------------------------------------
    @staticmethod
    def _process_monthly_data(program_type, aggregated_data, account):
        """Processing monthly data by excluding rows with 0 values in the needed columns."""
        all_journeys = []
        fields_to_ignore = {
            "org_unit_id",
            "year",
            "month",
            "dhis2_id",
            "period",
            "gender",
            "physiology_status",
            "nutrition_programme",
            "programme_type",
            "total_beneficiaries",
            "number_visits",
        }

        for row in aggregated_data:
            # Check if there is any value in the row
            has_data = any((row.get(field) or 0) > 0 for field in row if field not in fields_to_ignore)
            # Skip the row if all needed columns are 0
            if not has_data:
                continue

            journey_by_org_unit_period = MonthlyStatistics(
                account=account,
                programme_type=program_type,
                org_unit_id=row["org_unit_id"],
                dhis2_id=row["dhis2_id"],
                month=row["month"],
                year=row["year"],
                period=row["period"],
                gender=row.get("gender"),
                physiology_status=row.get("physiology_status"),
                nutrition_programme=row["nutrition_programme"],
                # --- Clinical Indicators ---
                oedema=row["oedema_cases"],
                muac_under_11_5=row.get("muac_under_11_5"),
                muac_11_5_12_4=row.get("muac_11_5_12_4"),
                muac_above_12_5=row.get("muac_above_12_5"),
                muac_under_23=row.get("muac_under_23"),
                muac_above_23=row.get("muac_above_23"),
                whz_score_2=row.get("whz_score_2"),
                whz_score_3=row.get("whz_score_3"),
                whz_score_3_2=row.get("whz_score_3_2"),
                community_health_worker_muac_under_11_5=row.get("community_health_worker_muac_under_11_5"),
                community_health_worker_muac_11_5_12_4=row.get("community_health_worker_muac_11_5_12_4"),
                community_health_worker_oedema=row.get("community_health_worker_oedema"),
                community_health_worker_muac_under_23=row.get("community_health_worker_muac_under_23"),
                community_health_worker_muac_above_23=row.get("community_health_worker_muac_above_23"),
                # --- Admissions ---
                admission_type_new_case=row["admission_type_new_case"],
                admission_type_relapse=row["admission_type_relapse"],
                admission_type_returned_defaulter=row["admission_type_returned_defaulter"],
                admission_type_returned_referral=row["admission_type_returned_referral"],
                admission_type_transfer_from_other_tsfp=row["admission_type_transfer_from_other_tsfp"],
                admission_type_admission_sc_itp_otp=row["admission_type_admission_sc_itp_otp"],
                admission_type_transfer_sc_itp_otp=row["admission_type_transfer_sc_itp_otp"],
                exit_type_transfer_in_from_other_tsfp=row["exit_type_transfer_in_from_other_tsfp"],
                # --- Exits ---
                exit_type_cured=row["exit_type_cured"],
                exit_type_death=row["exit_type_death"],
                exit_type_defaulter=row["exit_type_defaulter"],
                exit_type_non_respondent=row["exit_type_non_respondent"],
                total_beneficiaries=row["total_beneficiaries"],
                number_visits=row["number_visits"],
            )
            all_journeys.append(journey_by_org_unit_period)
        return MonthlyStatistics.objects.bulk_create(all_journeys)

    @staticmethod
    def _get_screening_raw_data(form_ids, account, updated_at, page_size=5000):
        queryset = Instance.objects.filter(
            project__account=account, json__isnull=False, form__form_id__in=form_ids, deleted=False
        )
        if updated_at:
            queryset = queryset.filter(updated_at__gte=updated_at)
        queryset = queryset.annotate(
            week_monday=Cast(
                Func(
                    Concat(
                        Cast(Substr("period", 1, 4), CharField()),
                        Value(" "),
                        Cast(Substr("period", 6), CharField()),
                        Value(" 1"),
                    ),
                    Value("IYYY IW ID"),
                    function="TO_DATE",
                ),
                output_field=DateField(),
            ),
            json_u5_male_green=Cast(KeyTextTransform("u5_male_green", "json"), FloatField()),
            json_u5_female_green=Cast(KeyTextTransform("u5_female_green", "json"), output_field=FloatField()),
            json_u5_male_yellow=Cast(KeyTextTransform("u5_male_yellow", "json"), output_field=FloatField()),
            json_u5_female_yellow=Cast(KeyTextTransform("u5_female_yellow", "json"), output_field=FloatField()),
            json_u5_male_red=Cast(KeyTextTransform("u5_male_red", "json"), output_field=FloatField()),
            json_u5_female_red=Cast(KeyTextTransform("u5_female_red", "json"), output_field=FloatField()),
            json_u5_male_oedema=Cast(KeyTextTransform("u5_male_oedema", "json"), output_field=FloatField()),
            json_u5_female_oedema=Cast(KeyTextTransform("u5_female_oedema", "json"), output_field=FloatField()),
            json_pregnant_w_muac_gt_23=Cast(
                KeyTextTransform("pregnant_w_muac_gt_23", "json"), output_field=FloatField()
            ),
            json_pregnant_w_muac_lte_23=Cast(
                KeyTextTransform("pregnant_w_muac_lte_23", "json"), output_field=FloatField()
            ),
            json_lactating_w_muac_gt_23=Cast(
                KeyTextTransform("lactating_w_muac_gt_23", "json"), output_field=FloatField()
            ),
            json_lactating_w_muac_lte_23=Cast(
                KeyTextTransform("lactating_w_muac_lte_23", "json"), output_field=FloatField()
            ),
        ).annotate(
            yearMonth=Concat(
                Extract("week_monday", "year"),
                Func(
                    Cast(Extract("week_monday", "month"), CharField()),
                    Value(2),
                    Value("0"),
                    function="LPAD",
                ),
                output_field=CharField(),
            )
        )
        grouped_queryset = (
            queryset.values("yearMonth", "org_unit__parent")
            .annotate(
                period=F("yearMonth"),
                org_unit=F("org_unit__parent"),
                year=Cast(Substr("yearMonth", 1, 4), IntegerField()),
                month=Cast(Substr("yearMonth", 5, 2), IntegerField()),
                u5_male_green=Sum("json_u5_male_green"),
                u5_female_green=Sum("json_u5_female_green"),
                u5_male_yellow=Sum("json_u5_male_yellow"),
                u5_female_yellow=Sum("json_u5_female_yellow"),
                u5_male_red=Sum("json_u5_male_red"),
                u5_female_red=Sum("json_u5_female_red"),
                u5_male_oedema=Sum("json_u5_male_oedema"),
                u5_female_oedema=Sum("json_u5_female_oedema"),
                pregnant_w_muac_gt_23=Sum("json_pregnant_w_muac_gt_23"),
                pregnant_w_muac_lte_23=Sum("json_pregnant_w_muac_lte_23"),
                lactating_w_muac_gt_23=Sum("json_lactating_w_muac_gt_23"),
                lactating_w_muac_lte_23=Sum("json_lactating_w_muac_lte_23"),
            )
            .order_by("period", "org_unit")
        )
        paginator = Paginator(grouped_queryset, page_size)
        return paginator

    @staticmethod
    def screening_data(account, current_page_org_units):
        """As the value type in dhis2 is INTEGER_ZERO_OR_POSITIVE we need to convert the value in integer"""
        queryset = (
            ScreeningData.objects.filter(account=account)
            .filter(reduce(or_, current_page_org_units))
            .values("org_unit_id", "period")
            .annotate(
                u5_male_green=Cast(Coalesce(Sum("u5_male_green"), 0), IntegerField()),
                u5_female_green=Cast(Coalesce(Sum("u5_female_green"), 0), IntegerField()),
                u5_male_yellow=Cast(Coalesce(Sum("u5_male_yellow"), 0), IntegerField()),
                u5_female_yellow=Cast(Coalesce(Sum("u5_female_yellow"), 0), IntegerField()),
                u5_male_red=Cast(Coalesce(Sum("u5_male_red"), 0), IntegerField()),
                u5_female_red=Cast(Coalesce(Sum("u5_female_red"), 0), IntegerField()),
                u5_male_oedema=Cast(Coalesce(Sum("u5_male_oedema"), 0), IntegerField()),
                u5_female_oedema=Cast(Coalesce(Sum("u5_female_oedema"), 0), IntegerField()),
                pregnant_muac_lte_23=Cast(Coalesce(Sum("pregnant_w_muac_lte_23"), 0), IntegerField()),
                lactating_muac_lte_23=Cast(Coalesce(Sum("lactating_w_muac_lte_23"), 0), IntegerField()),
                pregnant_muac_gt_23=Cast(Coalesce(Sum("pregnant_w_muac_gt_23"), 0), IntegerField()),
                lactating_muac_gt_23=Cast(Coalesce(Sum("lactating_w_muac_gt_23"), 0), IntegerField()),
            )
        )
        rows = {(row["org_unit_id"], row["period"]): row for row in queryset}
        return rows

    @staticmethod
    def group_data_to_push_to_dhis2(account, org_unit_ids, page_size=5000, page_number=1):
        monthlyStatistics = MonthlyStatistics.objects.prefetch_related("account", "org_unit").filter(account=account)

        paginator = Paginator(org_unit_ids, page_size)
        current_page = paginator.get_page(page_number)
        current_page_org_units = current_page.object_list

        if current_page_org_units is not None and len(current_page_org_units) > 0:
            monthlyStatistics = monthlyStatistics.filter(reduce(or_, current_page_org_units))

        monthlyStatistics = monthlyStatistics.annotate(
            target_group=Case(
                When(programme_type="U5", then=F("gender")),
                When(programme_type="PLW", then=F("physiology_status")),
                default=Value("Unknown"),
            )
        )
        screening_data = ETL.screening_data(account, current_page_org_units)

        monthlyStatistics = (
            monthlyStatistics.values(
                "org_unit__name",
                "org_unit__id",
                "year",
                "month",
                "period",
                "nutrition_programme",
                "dhis2_id",
                "target_group",
            )
            .filter(target_group__isnull=False, dhis2_id__isnull=False)
            .exclude(nutrition_programme__in=EXCLUDED_PROGRAMMES)
            .annotate(
                orgUnitId=F("org_unit__id"),
                # When nutrition_programme=BSFP, in admission or followup forms, there is no admission type,
                # So we need to aggregate all other muac + whz score cases as new_case
                new_case=Sum(
                    Case(
                        When(
                            nutrition_programme="BSFP",
                            then=(
                                F("muac_under_11_5")
                                + F("muac_11_5_12_4")
                                + F("muac_above_12_5")
                                + F("muac_under_23")
                                + F("muac_above_23")
                                + F("whz_score_2")
                                + F("whz_score_3")
                                + F("whz_score_3_2")
                            ),
                        ),
                        default=F("admission_type_new_case"),
                    )
                ),
                relapse=Sum("admission_type_relapse"),
                returned_defaulter=Sum("admission_type_returned_defaulter"),
                returned_referral=Sum("admission_type_returned_referral"),
                transfer_to_tsfp=Sum("admission_type_transfer_from_other_tsfp"),
                admission_sc_itp_otp=Sum("admission_type_admission_sc_itp_otp"),
                transfer_sc_itp_otp=Sum("admission_type_transfer_sc_itp_otp"),
                transfer_from_other_tsfp=Sum("exit_type_transfer_in_from_other_tsfp"),
                muac_under_11_5=Sum("muac_under_11_5"),
                muac_11_5_12_4=Sum("muac_11_5_12_4"),
                muac_above_12_5=Sum("muac_above_12_5"),
                muac_under_23=Sum("muac_under_23"),
                muac_above_23=Sum("muac_above_23"),
                whz_score_2=Sum("whz_score_2"),
                whz_score_3=Sum("whz_score_3"),
                whz_score_3_2=Sum("whz_score_3_2"),
                oedema=Sum("oedema"),
                muac_under_23_pregnant=Sum(
                    "community_health_worker_muac_under_23", filter=Q(programme_type="PLW", target_group="pregnant")
                ),
                muac_above_23_pregnant=Sum(
                    "community_health_worker_muac_above_23", filter=Q(programme_type="PLW", target_group="pregnant")
                ),
                muac_under_23_breastfeeding=Sum(
                    "community_health_worker_muac_under_23",
                    filter=Q(programme_type="PLW", target_group="breastfeeding"),
                ),
                muac_above_23_breastfeeding=Sum(
                    "community_health_worker_muac_above_23",
                    filter=Q(programme_type="PLW", target_group="breastfeeding"),
                ),
                muac_under_11_5_male=Sum(
                    "community_health_worker_muac_under_11_5", filter=Q(programme_type="U5", target_group="Male")
                ),
                muac_under_11_5_female=Sum(
                    "community_health_worker_muac_under_11_5", filter=Q(programme_type="U5", target_group="Female")
                ),
                muac_11_5_12_4_male=Sum(
                    "community_health_worker_muac_11_5_12_4", filter=Q(programme_type="U5", target_group="Male")
                ),
                muac_11_5_12_4_female=Sum(
                    "community_health_worker_muac_11_5_12_4", filter=Q(programme_type="U5", target_group="Female")
                ),
                oedema_male=Sum("community_health_worker_oedema", filter=Q(programme_type="U5", target_group="Male")),
                oedema_female=Sum(
                    "community_health_worker_oedema", filter=Q(programme_type="U5", target_group="Female")
                ),
                cured=Sum("exit_type_cured"),
                death=Sum("exit_type_death"),
                defaulter=Sum("exit_type_defaulter"),
                non_respondent=Sum("exit_type_non_respondent"),
                transfer_in_from_other_tsfp=Sum("exit_type_transfer_in_from_other_tsfp"),
                total_beneficiaries=Sum("total_beneficiaries"),
            )
            .order_by("org_unit", "year", "month", "period")
        )
        # Loop on the monthly statistic in order to merge screening data and referals
        # from community worker cases with the monthly statistics one
        merged_data = []
        for monthlyStatistic in monthlyStatistics:
            key = (monthlyStatistic["org_unit__id"], monthlyStatistic["period"])
            screening = screening_data.get(key, {})
            community_health_worker_values = {}
            target_group = monthlyStatistic["target_group"]
            if target_group == "Male":
                community_health_worker_values = {
                    "muac_under_11_5_male": monthlyStatistic["muac_under_11_5_male"],
                    "muac_11_5_12_4_male": monthlyStatistic["muac_11_5_12_4_male"],
                    "oedema_male": monthlyStatistic["oedema_male"],
                }
            elif target_group == "Female":
                community_health_worker_values = {
                    "muac_under_11_5_female": monthlyStatistic.get("muac_under_11_5_female"),
                    "muac_11_5_12_4_female": monthlyStatistic.get("muac_11_5_12_4_female"),
                    "oedema_female": monthlyStatistic.get("oedema_female"),
                }
            elif target_group == "pregnant":
                community_health_worker_values = {
                    "muac_under_23_pregnant": monthlyStatistic.get("muac_under_23_pregnant"),
                }
            elif target_group == "breastfeeding":
                community_health_worker_values = {
                    "muac_under_23_breastfeeding": monthlyStatistic.get("muac_under_23_breastfeeding"),
                }
            monthlyStatistic["screening_reporting"] = {
                "Male": {
                    "u5_male_green": screening.get("u5_male_green"),
                    "u5_male_yellow": screening.get("u5_male_yellow"),
                    "u5_male_red": screening.get("u5_male_red"),
                    "u5_male_oedema": screening.get("u5_male_oedema"),
                },
                "Female": {
                    "u5_female_green": screening.get("u5_female_green"),
                    "u5_female_yellow": screening.get("u5_female_yellow"),
                    "u5_female_red": screening.get("u5_female_red"),
                    "u5_female_oedema": screening.get("u5_female_oedema"),
                },
                "pregnant": {
                    "muac_lte_23": screening.get("pregnant_muac_lte_23"),
                    "muac_gt_23": screening.get("pregnant_muac_gt_23"),
                },
                "breastfeeding": {
                    "muac_lte_23": screening.get("lactating_muac_lte_23"),
                    "muac_gt_23": screening.get("lactating_muac_gt_23"),
                },
            }
            monthlyStatistic["community_health_worker"] = {f"{target_group}": community_health_worker_values}
            merged_data.append(monthlyStatistic)
        return merged_data, current_page

    def missing_entities_in_analytics_tables(self, account, entity_type, user):
        entities = (
            Entity.objects.filter_for_user(user)
            .filter(
                account_id=account, entity_type_id=entity_type, deleted_at__isnull=True, beneficiary__id__isnull=True
            )
            .annotate(beneficiary_id=F("beneficiary__id"), entity_id=F("id"), profile=F("attributes__json"))
            .values("entity_id", "uuid", "deleted_at", "beneficiary_id", "profile")
        )
        return entities

    def get_org_unit_and_period_with_updated_data(self, updated_at=None):
        visit_date = Coalesce(
            Cast(KeyTextTransform("visit_date", "json"), DateField()),
            Cast(KeyTextTransform("_visit_date", "json"), DateField()),
            Cast(F("updated_at"), DateField()),
            Cast(F("source_updated_at"), DateField()),
            Cast(F("source_created_at"), DateField()),
            Cast(F("created_at"), DateField()),
        )
        query_set = (
            (
                Instance.objects.filter(entity__entity_type__code=self.entity_type)
                .select_related("entity__entity_type")
                .annotate(
                    year=Cast(ExtractYear(visit_date), CharField()),
                    month=Cast(ExtractMonth(visit_date), CharField()),
                    yearMonth=Concat(
                        F("year"),
                        Func(
                            Cast(F("month"), CharField()),
                            Value(2),
                            Value("0"),
                            function="LPAD",
                        ),
                        output_field=CharField(),
                    ),
                )
            )
            .exclude(deleted=True)
            .exclude(entity__deleted_at__isnull=False)
            .exclude(yearMonth__isnull=True)
            .exclude(yearMonth="")
        )
        if updated_at is not None:
            query_set = query_set.filter(updated_at__gte=updated_at)
        query_set = (
            query_set.values(
                "org_unit_id",
                "yearMonth",
            )
            .exclude(org_unit_id__isnull=True)
            .order_by("org_unit_id")
            .distinct()
        )
        group_org_unit_period = [Q(org_unit_id=row["org_unit_id"], period=row["yearMonth"]) for row in query_set]
        return Paginator(group_org_unit_period, 5000)

"""The form ids of the WFP ETL, by role (admission, followup, assistance, ...).

Constants only, so that any module (the ETL in ``common``, the steps of each country) can import them.
"""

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
# The only Bangladesh forms giving rations (the medical forms only give medication).
BANGLADESH_RATION_FORMS = BANGLADESH_NSEP_ASSISTANCE_FORMS | frozenset(
    {
        "child_assistance_admission_2_u6",
        "child_assistance_follow_up_2",
        "bsfp_child_visit_assistance",
        "bsfp_child_followup_visit_assistance",
        "wfp_coda_pbwg_assistance",
        "wfp_coda_pbwg_assistance_followup",
        "bsfp_pbwg_visit_assistance",
        "bsfp_pbwg_followup_visit_assistance",
    }
)

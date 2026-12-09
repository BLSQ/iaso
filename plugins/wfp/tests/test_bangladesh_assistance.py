from django.test import SimpleTestCase

from plugins.wfp.common import ETL
from plugins.wfp.management.commands.bangladesh.assistance import extract_bangladesh_rations, extract_bangladesh_steps
from plugins.wfp.models import Journey
from plugins.wfp.steps import extract_assistance, extract_medicines, extract_rations


# Shapes of real Bangladesh submissions (QA).
BSFP_IN_KIND = {
    "ration_given": "lns_mq",
    "ration_quantity": "28",
    "_lns_packets": "28",
    "_rusf_packets": "0",
    "_wsbp_packets": "0",
    "assistance_given": "in_kind",
    "opt_out_of_assistance": "0",
    "another_ration_provided": "0",
}
NSEP_CASH = {
    "_cash_total": "3",
    "cash_amount": "3.0",
    "_lns_packets": "0",
    "_rusf_packets": "0",
    "_wsbp_packets": "0",
    "assistance_given": "cash_voucher",
    "opt_out_of_assistance": "0",
    "another_ration_provided": "0",
}
BSFP_TOTALS = {
    "_cash_total": "0",
    "_lns_packets": "28",
    "_rusf_packets": "0",
    "_wsbp_packets": "0",
    "_rations_active": "0",
    "ration_quantity": "28",
    "ration_repeat": [{"ration_given": "", "assistance_given": "", "cash_amount": "3"}],
    "opt_out_of_assistance": "0",
    "another_ration_provided": "0",
}
BSFP_OPTED_OUT = {
    "_lns_packets": "0",
    "_rusf_packets": "0",
    "_wsbp_packets": "0",
    "_rations_active": "0",
    "ration_quantity": "0",
    "reason_opt_out": "other",
    "opt_out_of_assistance": "1",
}
BSFP_PBWG_TOTALS = {
    "_cash_amount": "5",
    "_wsb_packets": "4",
    "_oil_total_ml": "500",
    "_rusf_packets": "0",
    "_wsbp_packets": "0",
    "_rations_active": "1",
    "ration_repeat": [
        {
            "assistance_given": "other",
            "assistance_other_specify": "MMS",
            "_assistance_other_ration_unit_label": "Pieces",
            "assistance_other_ration_quantity": "30",
        }
    ],
}
U5_TSFP_SELECTED = {
    "_selected_rusf": "rusf",
    "_total_lns_packets": "0",
    "_total_wsb_packets": "0",
    "_total_wsbp_packets": "0",
    "_total_number_of_sachets": "14",
    "_total_number_of_sachets_rusf": "14",
    "_total_number_of_sachets_rutf": "0",
}
PBWG_TSFP = {
    "ration_type": "WSB+",
    "_wsb_packets": "2",
    "_rusf_packets": "0",
    "_selected_wsb": "wsb",
    "_total_oil_ml": "500",
    "_wsbp_packets": "0",
    "ration_repeat": [{"ration": "wsb", "_wsb_packets_rep": "2", "_sachets_rep": "2"}],
    "_total_number_of_sachets": "2",
}
CHILD_MEDICAL = {
    # The rations recorded on the medical forms are the assistance form's: never read.
    "_selected_rusf": "rusf",
    "_total_number_of_sachets_rusf": "14",
    "ration_type_tsfp": "rusf",
    "quantity": "14",
    "ors_given__bool__": "1",
    "deworming": "1",
    "measles_status": "1",
    "treated_for_malaria__bool__": "1",
    "how_was_treated": "asaqwt45_9kg_25mg675mg_daily_for3days",
}
PBWG_MEDICAL = {
    "_selected_wsb": "wsb",
    "_wsb_packets": "2",
    "ration": "wsb",
    "quantity": "2",
    "_total_oil_ml": "500",
    "treated_for_malaria": "yes",
}


class BangladeshRationsTestCase(SimpleTestCase):
    """The rations given on the Bangladesh assistance forms."""

    def test_bsfp_nsep_single_assistance(self):
        self.assertEqual(extract_bangladesh_rations(BSFP_IN_KIND), [{"type": "lns_mq", "quantity": 28.0}])
        self.assertEqual(extract_bangladesh_rations(NSEP_CASH), [{"type": "cash_voucher", "quantity": 3.0}])

    def test_bsfp_nsep_totals(self):
        self.assertEqual(extract_bangladesh_rations(BSFP_TOTALS), [{"type": "lns_mq", "quantity": 28.0}])

    def test_bsfp_pbwg_totals_with_oil_cash_and_other_assistance(self):
        self.assertEqual(
            extract_bangladesh_rations(BSFP_PBWG_TOTALS),
            [
                {"type": "wsb", "quantity": 4.0},
                {"type": "cash_voucher", "quantity": 5.0},
                {"type": "oil_ml", "quantity": 500.0},
                {"type": "MMS (Pieces)", "quantity": 30.0},
            ],
        )

    def test_opted_out_gives_nothing(self):
        self.assertEqual(extract_bangladesh_rations(BSFP_OPTED_OUT), [])

    def test_opted_out_gives_nothing_even_with_a_ration_recorded(self):
        # The totals are 0, so the single ration (`ration_given`) would otherwise be read.
        data = {
            **BSFP_OPTED_OUT,
            "assistance_given": "in_kind",
            "ration_given": "lns_mq",
            "ration_quantity": "28",
            "another_ration_provided": "1",
            "other_ration_specify": "LNS-MQ",
            "other_ration_quantity": "28",
        }
        self.assertEqual(extract_bangladesh_rations(data), [])

    def test_totals_at_zero_fall_back_to_the_single_ration(self):
        # Earlier versions of the BSFP/NSEP forms: no totals, the ration given is only in `ration_given`.
        data = {**BSFP_IN_KIND, "_lns_packets": "0"}
        self.assertEqual(extract_bangladesh_rations(data), [{"type": "lns_mq", "quantity": 28.0}])

    def test_main_assistance_typed_in_as_other(self):
        data = {
            "_lns_packets": "0",
            "assistance_given": "other",
            "assistance_other_specify": "LNS",
            "main_other_ration_quantity": "28.0",
        }
        self.assertEqual(extract_bangladesh_rations(data), [{"type": "LNS", "quantity": 28.0}])

    def test_another_ration_provided(self):
        data = {
            **NSEP_CASH,
            "another_ration_provided": "1",
            "other_ration_specify": "LNS-MQ",
            "_other_ration_unit_label": "Sachet",
            "other_ration_quantity": "28.0",
        }
        self.assertEqual(
            extract_bangladesh_rations(data),
            [{"type": "cash_voucher", "quantity": 3.0}, {"type": "LNS-MQ (Sachet)", "quantity": 28.0}],
        )
        data["another_ration_provided"] = "0"
        self.assertEqual(extract_bangladesh_rations(data), [{"type": "cash_voucher", "quantity": 3.0}])

    def test_u5_tsfp_selected_rations(self):
        self.assertEqual(extract_bangladesh_rations(U5_TSFP_SELECTED), [{"type": "rusf", "quantity": 14.0}])

    def test_u5_tsfp_ration_repeat_when_none_selected(self):
        data = {"ration_repeat": '[{"ration": "rusf", "_rusf_packets_rep": "", "manual_quantity": "10"}]'}
        self.assertEqual(extract_bangladesh_rations(data), [{"type": "rusf", "quantity": 10.0}])

    def test_u5_tsfp_single_ration(self):
        data = {"ration_type_tsfp": "rusf", "_total_number_of_sachets": "14"}
        self.assertEqual(extract_bangladesh_rations(data), [{"type": "rusf", "quantity": 14.0, "ration_size": None}])

    def test_pbwg_tsfp_selected_ration_and_oil(self):
        self.assertEqual(
            extract_bangladesh_rations(PBWG_TSFP),
            [{"type": "wsb", "quantity": 2.0}, {"type": "oil_ml", "quantity": 500.0}],
        )

    def test_pbwg_tsfp_oil_of_earlier_versions(self):
        data = {"_selected_wsb": "wsb", "_wsb_packets": "3", "oil_ration_given": "yes", "oil_ration": "1000"}
        self.assertEqual(
            extract_bangladesh_rations(data),
            [{"type": "wsb", "quantity": 3.0}, {"type": "oil_ml", "quantity": 1000.0}],
        )
        data["oil_ration_given"] = "no"
        self.assertEqual(extract_bangladesh_rations(data), [{"type": "wsb", "quantity": 3.0}])

    def test_nothing_given(self):
        self.assertEqual(extract_bangladesh_rations({}), [])


class BangladeshMedicationTestCase(SimpleTestCase):
    """The medication given on the Bangladesh medical forms."""

    def test_child_medication(self):
        self.assertEqual(
            extract_medicines(CHILD_MEDICAL),
            [
                {"type": "ORS", "quantity": 1},
                {"type": "albendazole", "quantity": 1},
                {"type": "Malaria treatment", "quantity": 1},
            ],
        )

    def test_pbwg_medication(self):
        self.assertEqual(extract_medicines(PBWG_MEDICAL), [{"type": "Malaria treatment", "quantity": 1}])

    def test_nothing_given(self):
        data = {"ors_given__bool__": "0", "deworming": "0", "treated_for_malaria__bool__": "0", "measles_status": "1"}
        self.assertEqual(extract_medicines(data), [])


class BangladeshStepsTestCase(SimpleTestCase):
    """Rations only come from the assistance forms, medication only from the medical forms."""

    def test_rations_only_from_the_assistance_forms(self):
        for form_id in ("bsfp_child_visit_assistance", "nsep_child_followup_visit_assistance"):
            with self.subTest(form_id=form_id):
                self.assertEqual(
                    extract_bangladesh_steps(form_id, BSFP_IN_KIND), [{"type": "lns_mq", "quantity": 28.0}]
                )
        self.assertEqual(
            extract_bangladesh_steps("wfp_coda_pbwg_assistance_followup", PBWG_TSFP),
            [{"type": "wsb", "quantity": 2.0}, {"type": "oil_ml", "quantity": 500.0}],
        )

    def test_medical_forms_only_give_medication(self):
        self.assertEqual(
            [step["type"] for step in extract_bangladesh_steps("Child Medical Admission_2_u6", CHILD_MEDICAL)],
            ["ORS", "albendazole", "Malaria treatment"],
        )
        self.assertEqual(
            extract_bangladesh_steps("wfp_coda_medical_visit_PBWG", PBWG_MEDICAL),
            [{"type": "Malaria treatment", "quantity": 1}],
        )
        self.assertEqual(extract_bangladesh_steps("wfp_coda_medical_follow_up_visit_PBWG", PBWG_TSFP), [])

    def test_other_forms_give_nothing(self):
        for form_id in ("bsfp_child_visit", "nsep_child_visit", "Anthropometric visit child_U6", "bsfp_pbwg_visit"):
            with self.subTest(form_id=form_id):
                self.assertEqual(extract_bangladesh_steps(form_id, {**BSFP_IN_KIND, **CHILD_MEDICAL}), [])


class BangladeshVisitStepsTestCase(SimpleTestCase):
    def _steps(self, entity_type, submissions):
        _visit, steps = ETL(entity_type)._process_visit(submissions, Journey(), 1)
        return [(step.assistance_type, step.quantity_given, step.instance_id) for step in steps]

    def test_bangladesh_visit_steps(self):
        submissions = [
            {"id": 1, "form__form_id": "Anthropometric visit child_U6", "json": {}, "source_created_at": None},
            {"id": 2, "form__form_id": "Child Medical Admission_2_u6", "json": CHILD_MEDICAL},
            {"id": 3, "form__form_id": "child_assistance_admission_2_u6", "json": U5_TSFP_SELECTED},
        ]
        self.assertEqual(
            self._steps("bangladesh_under5", submissions),
            [
                ("ORS", 1.0, 2),
                ("albendazole", 1.0, 2),
                ("Malaria treatment", 1.0, 2),
                ("rusf", 14.0, 3),
            ],
        )

    def test_other_countries_visits_are_not_affected(self):
        data = {"ration_type_tsfp": "rusf", "_total_number_of_sachets": "14", "ors_given": "yes"}
        submissions = [
            {"id": 1, "form__form_id": "Anthropometric visit child", "json": {}, "source_created_at": None},
            {"id": 2, "form__form_id": "child_assistance_follow_up", "json": data},
        ]
        self.assertEqual(
            extract_assistance(data),
            [{"type": "ORS", "quantity": 1}, {"type": "rusf", "quantity": 14.0, "ration_size": None}],
        )
        for entity_type in ("ssd_under5", "ethiopia_under5", "nigeria_under5"):
            with self.subTest(entity_type=entity_type):
                self.assertEqual(self._steps(entity_type, submissions), [("ORS", 1.0, 2), ("rusf", 14.0, 2)])


class SharedFormsOfOtherCountriesTestCase(SimpleTestCase):
    """The forms shared with the other countries are read the same way there."""

    def test_medical_forms(self):
        # South Sudan / Ethiopia "Child Medical Admission"
        data = {"deworming": "1", "ors_given__bool__": "1", "treated_for_malaria__bool__": "1"}
        self.assertEqual(
            [item["type"] for item in extract_assistance(data)], ["ORS", "albendazole", "Malaria treatment"]
        )
        # South Sudan / Nigeria PBWG
        self.assertEqual(
            extract_assistance({"treated_for_malaria": "yes"}), [{"type": "Malaria treatment", "quantity": 1}]
        )
        self.assertEqual(extract_assistance({"treated_for_malaria": "no", "deworming": "0"}), [])

    def test_bsfp_assistance_without_totals_keeps_its_single_ration(self):
        # South Sudan "PBWG_BSFP" / "Anthropometric_BSFP_child_2": none of the totals, selected or repeated rations.
        data = {"assistance_given": "in_kind", "ration": "csb", "quantity": "3"}
        self.assertEqual(extract_rations(data), [{"type": "csb", "quantity": 3.0, "ration_size": None}])

    def test_a_ration_is_given_once(self):
        # South Sudan "wfp_coda_pbwg_assistance": `ration_type` is the label of `ration`.
        data = {"ration": "csb", "ration_type": "CSB++: 1 packet per week", "_total_number_of_sachets": "4"}
        self.assertEqual(extract_rations(data), [{"type": "csb", "quantity": 4.0, "ration_size": None}])


class RationPacketsTestCase(SimpleTestCase):
    """A ration is counted in the packets of its type the form computes, not in the sachets estimated from the days."""

    def test_packets_rather_than_a_fraction_of_weeks(self):
        # wfp_coda_pbwg_assistance_followup: 17 days of WSB++ are 2.43 "sachets", but 2 packets are given.
        data = {"ration": "wsbp", "_wsbp_packets": "2", "_wsb_packets": "0", "_total_number_of_sachets": "2.43"}
        self.assertEqual(extract_rations(data), [{"type": "wsbp", "quantity": 2.0, "ration_size": None}])

    def test_packets_typed_in_manually(self):
        # child_assistance_follow_up_2: 3 packets of RUSF typed in, for 5 days (5 sachets).
        data = {
            "ration_type_tsfp": "rusf",
            "quantity_manual": "3",
            "_rusf_packets": "3",
            "_total_number_of_sachets": "5",
        }
        self.assertEqual(extract_rations(data), [{"type": "rusf", "quantity": 3.0, "ration_size": None}])

    def test_tsfp_cereals_in_packets(self):
        # child_assistance_follow_up_2 / ethiopia_child_assistance_follow_up: no sachets for the cereals.
        for ration_type, field in (("wsb", "_wsb_packets"), ("csb", "_csb_packets")):
            with self.subTest(ration_type):
                data = {"ration_type_tsfp": ration_type, field: "2", "_total_number_of_sachets": ""}
                self.assertEqual(extract_rations(data), [{"type": ration_type, "quantity": 2.0, "ration_size": None}])

    def test_sachets_without_packets(self):
        # RUTF, and the versions of the forms without packets.
        data = {"ration_type_otp": "rutf", "_total_number_of_sachets": "70", "_total_number_of_sachets_rutf": "70"}
        self.assertEqual(extract_rations(data), [{"type": "rutf", "quantity": 70.0, "ration_size": None}])
        data = {"ration_type_tsfp": "rusf", "_total_number_of_sachets": "14"}
        self.assertEqual(extract_rations(data), [{"type": "rusf", "quantity": 14.0, "ration_size": None}])

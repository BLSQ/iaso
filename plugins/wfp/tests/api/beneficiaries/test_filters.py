import uuid

from datetime import date, datetime, timezone

from django.core.exceptions import ValidationError
from django.db.models import F
from django.test import SimpleTestCase
from rest_framework import status

from iaso import models as m
from iaso.test import APITestCase
from plugins.wfp.api.beneficiaries.filters import IdFilter, ordering_from_param
from plugins.wfp.models import Beneficiary, BeneficiaryStatus, Journey, Visit
from plugins.wfp.tests.api.beneficiaries.common import (
    BENEFICIARIES_URL,
    CODA_EXPORT_URL,
    EXPORT_PERIOD,
    INVALID_IDS,
    BeneficiariesTestData,
)


class IdFilterTestCase(SimpleTestCase):
    def test_positive_integers_only(self):
        field = IdFilter().field
        self.assertEqual(field.clean("12"), 12)
        for value in INVALID_IDS:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                field.clean(value)


class OrderingFromParamTestCase(SimpleTestCase):
    def test_most_recent_visits_by_default(self):
        expected = [F("last_visit_date").desc(nulls_last=True), "-id"]
        self.assertEqual(ordering_from_param(""), expected)
        self.assertEqual(ordering_from_param(None), expected)

    def test_several_fields_ascending_and_descending(self):
        actual = ordering_from_param("gender,-birth_date")
        expected = [F("gender").asc(nulls_last=True), F("birth_date").desc(nulls_last=True), "-id"]
        self.assertEqual(actual, expected)

    def test_unknown_fields_are_ignored(self):
        actual = ordering_from_param("-password,entity_id")
        expected = [F("entity_id").asc(nulls_last=True), "-id"]
        self.assertEqual(actual, expected)


class BeneficiaryFilterTestCase(BeneficiariesTestData, APITestCase):
    """`BeneficiaryFilter` through the list (it reaches the view to hand it the visit scope)."""

    def _assert_invalid_ids(self, key):
        """Values that are not ids are rejected by the list and the exports."""
        self.client.force_authenticate(self.user)
        for value in INVALID_IDS:
            for url in (BENEFICIARIES_URL, CODA_EXPORT_URL):
                with self.subTest(key=key, value=value, url=url):
                    response = self.client.get(url, {**EXPORT_PERIOD, key: value})
                    self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)

    def test_list_is_ordered_by_last_visit_by_default(self):
        data = self._beneficiaries(self.user)
        # both have their last visit on the same day: the most recent beneficiary first
        self.assertEqual([b["entity_id"] for b in data["results"]], [self.rubkona_entity.id, self.entity.id])
        data = self._beneficiaries(self.user, {"order": "entity_id"})
        self.assertEqual([b["entity_id"] for b in data["results"]], [self.entity.id, self.rubkona_entity.id])

    def test_programme_filter_keeps_all_journeys_in_counts(self):
        Journey.objects.create(
            beneficiary=Beneficiary.objects.get(entity=self.entity), nutrition_programme="BSFP", programme_type="U5"
        )
        data = self._beneficiaries(self.user, {"programme": "BSFP"})
        self.assertEqual([(b["entity_id"], b["journeys_count"]) for b in data["results"]], [(self.entity.id, 2)])
        self.assertEqual(self._beneficiaries(self.user, {"programme": "OTP"})["results"], [])

    def test_org_unit_group_keeps_the_visits_in_the_group(self):
        data = self._beneficiaries(self.user, {"org_unit_group": self.group.id})
        self.assertEqual([b["entity_id"] for b in data["results"]], [self.entity.id])
        self.assertEqual(data["results"][0]["visits_count"], 1)
        self.assertEqual(
            [v["org_unit_name"] for j in data["results"][0]["journeys"] for v in j["visits"]], ["Bentiu PHCC"]
        )

    def test_restricted_user_only_sees_their_facilities(self):
        data = self._beneficiaries(self.partner)
        self.assertEqual([b["entity_id"] for b in data["results"]], [self.entity.id])
        self.assertEqual(data["results"][0]["visits_count"], 1)

    def test_restricted_user_with_a_group(self):
        cases = {
            "group with their facility": (self.group.id, [self.entity.id]),
            "group outside their facilities": (self.rubkona_group.id, []),
            "group of another account": (self.other_group.id, []),
        }
        for case, (group_id, expected) in cases.items():
            with self.subTest(case):
                self.assertEqual(self._entity_ids(self.partner, {"org_unit_group": group_id}), expected)

    # ids passed to the filters: real ids, ids that do not exist, ids of another account and values that are not ids

    def test_entity_type_filter_ids(self):
        all_entities = sorted([self.entity.id, self.rubkona_entity.id])
        cases = {
            "real id": (self.entity.entity_type_id, all_entities),
            "missing id": (self._missing_id(m.EntityType), []),
            "id of another account": (self.other_entity.entity_type_id, []),
        }
        for case, (value, expected) in cases.items():
            with self.subTest(case):
                self.assertEqual(self._entity_ids(self.user, {"entity_type": value}), expected)
        self._assert_invalid_ids("entity_type")

    def test_org_unit_group_filter_ids(self):
        cases = {
            "real id": (self.group.id, [self.entity.id]),
            "missing id": (self._missing_id(m.Group), []),
            "id of another account": (self.other_group.id, []),
        }
        for case, (value, expected) in cases.items():
            with self.subTest(case):
                self.assertEqual(self._entity_ids(self.user, {"org_unit_group": value}), expected)
        self._assert_invalid_ids("org_unit_group")

    def test_group_of_another_account_is_valid_for_that_account(self):
        # the group is real: it only matches nothing for the users of other accounts
        self.assertEqual(
            self._entity_ids(self.other_user, {"org_unit_group": self.other_group.id}), [self.other_entity.id]
        )
        self.assertEqual(self._entity_ids(self.other_user, {"org_unit_group": self.group.id}), [])

    def test_search_ids(self):
        # fixed uuids, starting with digits only: random ones sometimes do. They start with 0, as no id does: a
        # number is searched both as an id and as the start of a uuid, so `search=<id>` must not match them by uuid
        self.entity.uuid = uuid.UUID("01234567-0000-4000-8000-000000000000")
        self.entity.save()
        self.other_entity.uuid = uuid.UUID("98765432-0000-4000-8000-000000000000")
        self.other_entity.save()
        lettered_entity = m.Entity.objects.create(
            entity_type=self.entity.entity_type,
            account=self.account,
            uuid=uuid.UUID("01234567-abcd-4ef0-8abc-def012345678"),
        )
        lettered_journey = Journey.objects.create(
            beneficiary=Beneficiary.objects.create(
                entity=lettered_entity, account=self.account, birth_date=date(2025, 1, 1)
            ),
            nutrition_programme="TSFP",
        )
        Visit.objects.create(
            journey=lettered_journey,
            date=datetime(2026, 5, 1, tzinfo=timezone.utc),
            number=1,
            org_unit=self.facility,
        )

        cases = {
            "real id": (self.entity.id, [self.entity.id]),
            "start of the uuid, digits only": ("01234567", [self.entity.id, lettered_entity.id]),
            "start of the uuid": ("01234567-abcd", [lettered_entity.id]),
            "missing id": (self._missing_id(m.Entity), []),
            "id of another account": (self.other_entity.id, []),
            "uuid of another account": ("98765432-0000-4000-8000-000000000000", []),
            "start of the uuid of another account": ("98765432", []),
            # not an id: searched as the start of a uuid
            "not a number": ("xyz", []),
            "negative": ("-1", []),
        }
        for case, (value, expected) in cases.items():
            with self.subTest(case):
                self.assertEqual(self._entity_ids(self.user, {"search": value}), expected)


class CategoryFilterTestCase(BeneficiariesTestData, APITestCase):
    """`category`: the entity is admitted on 1 May (Bentiu) and followed up on 15 May (Rubkona), the Rubkona
    beneficiary is admitted on 15 May (Rubkona)."""

    MAY_10_TO_20 = {"visit_date_after": "2026-05-10", "visit_date_before": "2026-05-20"}
    MAY_1_TO_20 = {"visit_date_after": "2026-05-01", "visit_date_before": "2026-05-20"}

    def test_new_admissions_are_admitted_in_the_period(self):
        params = {**self.MAY_10_TO_20, "category": "new_admissions"}
        self.assertEqual(self._entity_ids(self.user, params), [self.rubkona_entity.id])
        # admitted before the followup of the 15th
        params = {"visit_date_after": "2026-05-01", "visit_date_before": "2026-05-10", "category": "new_admissions"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id])

    def test_admitted_and_followed_up_in_the_period_is_an_existing_followup_only(self):
        params = {**self.MAY_1_TO_20, "category": "new_admissions"}
        self.assertEqual(self._entity_ids(self.user, params), [self.rubkona_entity.id])
        params = {**self.MAY_1_TO_20, "category": "existing_followups"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id])

    def test_existing_followups_are_followed_up_in_the_period(self):
        params = {**self.MAY_10_TO_20, "category": "existing_followups"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id])
        # admitted before the period, without a followup in it
        params = {"visit_date_after": "2026-05-01", "visit_date_before": "2026-05-10", "category": "existing_followups"}
        self.assertEqual(self._entity_ids(self.user, params), [])

    def test_without_a_period(self):
        self.assertEqual(self._entity_ids(self.user, {"category": "new_admissions"}), [self.rubkona_entity.id])
        self.assertEqual(self._entity_ids(self.user, {"category": "existing_followups"}), [self.entity.id])

    def test_visits_of_the_scope_only(self):
        # the followup of the entity is in Rubkona, outside the group of the partner
        params = {**self.MAY_1_TO_20, "org_unit_group": self.group.id}
        self.assertEqual(self._entity_ids(self.user, {**params, "category": "existing_followups"}), [])
        self.assertEqual(self._entity_ids(self.user, {**params, "category": "new_admissions"}), [self.entity.id])
        # the admission of the entity is outside the Rubkona group: its visit there is still a followup
        params = {**self.MAY_1_TO_20, "org_unit_group": self.rubkona_group.id}
        self.assertEqual(self._entity_ids(self.user, {**params, "category": "existing_followups"}), [self.entity.id])
        self.assertEqual(
            self._entity_ids(self.user, {**params, "category": "new_admissions"}), [self.rubkona_entity.id]
        )

    def test_visits_numbered_from_0(self):
        Visit.objects.filter(journey__beneficiary__entity=self.entity).update(number=F("number") - 1)
        params = {**self.MAY_10_TO_20, "category": "existing_followups"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id])
        params = {**self.MAY_10_TO_20, "category": "new_admissions"}
        self.assertEqual(self._entity_ids(self.user, params), [self.rubkona_entity.id])

    def test_exited_journeys_are_left_out(self):
        Journey.objects.filter(beneficiary__entity=self.rubkona_entity).update(exit_type="cured")
        Journey.objects.filter(beneficiary__entity=self.entity).update(exit_type="defaulter")
        for category in ("new_admissions", "existing_followups"):
            for period in (self.MAY_1_TO_20, {}):
                with self.subTest(category=category, period=period):
                    self.assertEqual(self._entity_ids(self.user, {**period, "category": category}), [])

    def test_an_exited_journey_does_not_hide_the_ongoing_one(self):
        # the entity exited its first journey, then was admitted again in the period
        Journey.objects.filter(beneficiary__entity=self.entity).update(exit_type="cured")
        journey = Journey.objects.create(
            beneficiary=Beneficiary.objects.get(entity=self.entity), nutrition_programme="BSFP"
        )
        Visit.objects.create(
            journey=journey, date=datetime(2026, 5, 18, tzinfo=timezone.utc), number=1, org_unit=self.facility
        )
        params = {**self.MAY_10_TO_20, "category": "new_admissions"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id, self.rubkona_entity.id])
        params = {**self.MAY_10_TO_20, "category": "existing_followups"}
        self.assertEqual(self._entity_ids(self.user, params), [])

    def test_several_categories(self):
        both = "new_admissions,existing_followups"
        expected = [self.entity.id, self.rubkona_entity.id]
        self.assertEqual(self._entity_ids(self.user, {**self.MAY_1_TO_20, "category": both}), expected)
        self.assertEqual(self._entity_ids(self.user, {**self.MAY_10_TO_20, "category": both}), expected)
        self.assertEqual(self._entity_ids(self.user, {"category": both}), expected)
        # admitted before the period, without a followup in it: in none of them
        params = {"visit_date_after": "2026-05-16", "visit_date_before": "2026-05-20", "category": both}
        self.assertEqual(self._entity_ids(self.user, params), [])

    def _exit(self, entity, end_date, exit_type="cured"):
        Journey.objects.filter(beneficiary__entity=entity).update(exit_type=exit_type, end_date=end_date)

    def test_exited_in_the_period(self):
        self._exit(self.entity, date(2026, 5, 15))
        params = {**self.MAY_10_TO_20, "category": "exited"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id])
        # exited after the period
        params = {"visit_date_after": "2026-05-01", "visit_date_before": "2026-05-10", "category": "exited"}
        self.assertEqual(self._entity_ids(self.user, params), [])
        # without a period, whenever they exited
        self.assertEqual(self._entity_ids(self.user, {"category": "exited"}), [self.entity.id])

    def test_exited_whatever_the_exit_type(self):
        for exit_type in ("cured", "defaulter", "dismissed_due_to_cheating", "transfer_to_tsfp"):
            with self.subTest(exit_type):
                self._exit(self.entity, date(2026, 5, 15), exit_type)
                params = {**self.MAY_10_TO_20, "category": "exited"}
                self.assertEqual(self._entity_ids(self.user, params), [self.entity.id])

    def test_exited_with_a_journey_still_ongoing_is_left_out(self):
        # the entity exited its first journey, then was admitted again
        self._exit(self.entity, date(2026, 5, 15))
        journey = Journey.objects.create(
            beneficiary=Beneficiary.objects.get(entity=self.entity), nutrition_programme="BSFP"
        )
        Visit.objects.create(
            journey=journey, date=datetime(2026, 5, 18, tzinfo=timezone.utc), number=1, org_unit=self.facility
        )
        self.assertEqual(self._entity_ids(self.user, {**self.MAY_10_TO_20, "category": "exited"}), [])
        # still a new admission
        params = {**self.MAY_10_TO_20, "category": "new_admissions"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id, self.rubkona_entity.id])

    def test_exited_in_the_scope_only(self):
        # the Rubkona beneficiary was only visited in Rubkona, outside the group of the partner
        self._exit(self.rubkona_entity, date(2026, 5, 15))
        params = {**self.MAY_10_TO_20, "category": "exited"}
        self.assertEqual(self._entity_ids(self.user, {**params, "org_unit_group": self.group.id}), [])
        self.assertEqual(
            self._entity_ids(self.user, {**params, "org_unit_group": self.rubkona_group.id}), [self.rubkona_entity.id]
        )

    def test_exited_with_the_other_categories(self):
        self._exit(self.rubkona_entity, date(2026, 5, 15))
        params = {**self.MAY_10_TO_20, "category": "existing_followups,exited"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id, self.rubkona_entity.id])
        # the exited journey is not a new admission anymore
        params = {**self.MAY_10_TO_20, "category": "new_admissions"}
        self.assertEqual(self._entity_ids(self.user, params), [])

    def test_invalid_category(self):
        self.client.force_authenticate(self.user)
        for url in (BENEFICIARIES_URL, CODA_EXPORT_URL):
            for value in ("unknown", "new_admissions,unknown"):
                with self.subTest(url=url, value=value):
                    response = self.client.get(url, {**EXPORT_PERIOD, "category": value})
                    self.assertJSONResponse(response, status.HTTP_400_BAD_REQUEST)


class OutcomeFiltersTestCase(BeneficiariesTestData, APITestCase):
    """`home_visit` and `referral`: the entity has a U5 TSFP journey visited on May 1st and 15th.

    The account has the home visits of all the programmes, and the referrals of TSFP and BSFP.
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.journey = Journey.objects.get(beneficiary__entity=cls.entity)
        cls.first_visit, cls.last_visit = Visit.objects.filter(journey=cls.journey).order_by("number")

        def status(type_, key, label, programme="", programme_type=""):
            return BeneficiaryStatus(
                account=cls.account,
                type=type_,
                programme=programme,
                programme_type=programme_type,
                key=key,
                label=label,
            )

        BeneficiaryStatus.objects.bulk_create(
            [
                status("home_visit", "no_weight_gain", "No Weight Gain"),
                status("home_visit", "missed_visit", "Absentee"),
                status("home_visit", "defaulter", "Defaulter"),
                status("home_visit", "non_respondent", "Non-respondent"),
                status("referral", "phc", "Referred to PHC/SC", "TSFP", "U5"),
                status("referral", "sc", "Referred to PHC/SC", "TSFP", "U5"),
                status("referral", "phc", "Referred to PHC", "TSFP", "PLW"),
                status("referral", "transfer_to_otp", "Referred to OTP", "TSFP", "U5"),
                status("referral", "transfer_to_bsfp", "Cured/admitted in BSFP/NSEP", "TSFP"),
                status("referral", "transfer_to_tsfp", "Referred to TSFP", "BSFP"),
                status("referral", "transfer_to_otp", "Referred to OTP", "BSFP", "U5"),
            ]
        )

    def _assert_rejected(self, params):
        self.client.force_authenticate(self.user)
        self.assertJSONResponse(self.client.get(BENEFICIARIES_URL, params), status.HTTP_400_BAD_REQUEST)

    def _exit(self, exit_type, end_date=date(2026, 5, 20)):
        Journey.objects.filter(id=self.journey.id).update(exit_type=exit_type, end_date=end_date)

    def test_visit_status_in_the_period(self):
        Visit.objects.filter(id=self.first_visit.id).update(status="no_weight_gain")
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "no_weight_gain"}), [self.entity.id])
        self.assertEqual(
            self._entity_ids(self.user, {"home_visit": "no_weight_gain", "visit_date_after": "2026-05-02"}), []
        )
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "defaulter"}), [])

    def test_exit_in_the_period_although_the_journey_ended(self):
        self._exit("defaulter")
        period = {"visit_date_after": "2026-05-16", "visit_date_before": "2026-05-31"}
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "defaulter", **period}), [self.entity.id])
        self.assertEqual(
            self._entity_ids(self.user, {"home_visit": "defaulter", "visit_date_before": "2026-05-19"}), []
        )
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "non_respondent"}), [])

    def test_absentee_missed_the_visit_planned_at_the_last_visit(self):
        Visit.objects.filter(id=self.last_visit.id).update(next_visit_date=date(2026, 5, 29))
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "missed_visit"}), [self.entity.id])
        self.assertEqual(
            self._entity_ids(self.user, {"home_visit": "missed_visit", "visit_date_before": "2026-05-28"}), []
        )
        # a defaulter now
        self._exit("defaulter", date(2026, 6, 12))
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "missed_visit"}), [])

    def test_not_absentee_when_visited_after_the_planned_visit(self):
        Visit.objects.filter(id=self.first_visit.id).update(next_visit_date=date(2026, 5, 14))
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "missed_visit"}), [])

    def test_referral_from_the_programme_of_the_journey(self):
        self._exit("transfer_to_otp")
        self.assertEqual(
            self._entity_ids(self.user, {"programme": "TSFP", "referral": "transfer_to_otp"}), [self.entity.id]
        )
        # from any programme
        self.assertEqual(self._entity_ids(self.user, {"referral": "transfer_to_otp"}), [self.entity.id])
        # not from a programme having this referral but not the journey
        Journey.objects.create(beneficiary=self.journey.beneficiary, nutrition_programme="BSFP", programme_type="U5")
        self.assertEqual(self._entity_ids(self.user, {"programme": "BSFP", "referral": "transfer_to_otp"}), [])
        # not a referral of the account from OTP, nor from TSFP
        self._assert_rejected({"programme": "OTP", "referral": "transfer_to_otp"})
        self._assert_rejected({"programme": "TSFP", "referral": "transfer_to_tsfp"})

    def test_rules_of_the_programme_type_of_the_journey(self):
        # a child referred to SC is referred to PHC, not a woman
        Visit.objects.filter(id=self.last_visit.id).update(status="sc")
        self.assertEqual(self._entity_ids(self.user, {"programme": "TSFP", "referral": "phc,sc"}), [self.entity.id])
        Journey.objects.filter(id=self.journey.id).update(programme_type="PLW")
        self.assertEqual(self._entity_ids(self.user, {"programme": "TSFP", "referral": "phc,sc"}), [])
        self.assertEqual(self._entity_ids(self.user, {"programme": "TSFP", "referral": "phc"}), [])
        Visit.objects.filter(id=self.last_visit.id).update(status="phc")
        self.assertEqual(self._entity_ids(self.user, {"programme": "TSFP", "referral": "phc"}), [self.entity.id])
        # the option of the children has the same key, not the same label
        self.assertEqual(self._entity_ids(self.user, {"programme": "TSFP", "referral": "phc,sc"}), [])

    def test_rules_of_the_admin(self):
        # an option created in the admin: any rule of the ETL data
        self._exit("death")
        BeneficiaryStatus.objects.create(account=self.account, type="home_visit", key="death", label="Deceased")
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "death"}), [self.entity.id])

    def test_statuses_with_the_same_label_are_one_option(self):
        for exit_type in ("transferred_out", "transfer_to_tsfp"):
            BeneficiaryStatus.objects.create(
                account=self.account, type="referral", programme="TSFP", key=exit_type, label="To another TSFP"
            )
        for exit_type in ("transferred_out", "transfer_to_tsfp"):
            self._exit(exit_type)
            with self.subTest(exit_type=exit_type):
                params = {"programme": "TSFP", "referral": "transfer_to_tsfp,transferred_out"}
                self.assertEqual(self._entity_ids(self.user, params), [self.entity.id])
        # a status of the option is not an option
        self._assert_rejected({"programme": "TSFP", "referral": "transferred_out"})

    def test_home_visit_and_referral_together(self):
        self._exit("transfer_to_bsfp")
        Visit.objects.filter(id=self.first_visit.id).update(status="no_weight_gain")
        params = {"home_visit": "no_weight_gain", "referral": "transfer_to_bsfp"}
        self.assertEqual(self._entity_ids(self.user, params), [self.entity.id])
        self.assertEqual(self._entity_ids(self.user, {**params, "home_visit": "defaulter"}), [])

    def test_options_not_of_the_account_are_rejected(self):
        for params in (
            {"home_visit": "unknown"},
            {"referral": "unknown"},
            # of the account, but not of this programme
            {"programme": "TSFP", "referral": "transfer_to_tsfp"},
            {"programme": "NSEP", "referral": "transfer_to_tsfp"},
        ):
            with self.subTest(**params):
                self._assert_rejected(params)
        # nor of another account
        BeneficiaryStatus.objects.create(
            account=self.other_account, type="referral", programme="NSEP", key="transfer_to_tsfp", label="To TSFP"
        )
        self._assert_rejected({"programme": "NSEP", "referral": "transfer_to_tsfp"})

    def test_home_visit_of_a_programme_only_from_its_journeys(self):
        self._exit("defaulter")
        BeneficiaryStatus.objects.filter(key="defaulter").update(programme="BSFP")
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "defaulter"}), [])
        BeneficiaryStatus.objects.filter(key="defaulter").update(programme="TSFP")
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "defaulter"}), [self.entity.id])
        self._assert_rejected({"programme": "BSFP", "home_visit": "defaulter"})

    def test_home_visit_of_all_the_programmes_from_the_selected_one(self):
        self._exit("defaulter")
        Journey.objects.create(beneficiary=self.journey.beneficiary, nutrition_programme="BSFP", programme_type="U5")
        self.assertEqual(self._entity_ids(self.user, {"home_visit": "defaulter"}), [self.entity.id])
        # the defaulter is from TSFP
        self.assertEqual(self._entity_ids(self.user, {"programme": "BSFP", "home_visit": "defaulter"}), [])

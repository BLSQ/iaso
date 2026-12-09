from django.test import SimpleTestCase

from iaso.webforms.xml import (
    OrgUnitPicker,
    descriptor_has_org_unit_picker,
    parse_org_unit_picker,
    prepare_form_xml,
)


PICKER_FORM_XML = b"""<?xml version="1.0"?>
<h:html xmlns="http://www.w3.org/2002/xforms" xmlns:h="http://www.w3.org/1999/xhtml">
  <h:head>
    <h:title>Belgium referral</h:title>
    <model>
      <instance>
        <data id="belgium_referral">
          <card/>
          <site><facility><ou_id/><ou_name/><note/></facility></site>
          <meta><instanceID/></meta>
        </data>
      </instance>
      <bind nodeset="/data/card" type="barcode"/>
      <bind nodeset="/data/site/facility/ou_id" type="string" readonly="true()"/>
      <bind nodeset="/data/site/facility/ou_name" type="string" readonly="true()" required="true()"/>
      <bind nodeset="/data/site/facility/note" type="string" readonly="true()"/>
      <bind nodeset="/data/meta/instanceID" type="string" readonly="true()"/>
    </model>
  </h:head>
  <h:body>
    <input ref="/data/card"><label>Card</label></input>
    <repeat nodeset="/data/site">
      <group ref="/data/site/facility"
             intent="ex:org.bluesquare.iaso.action.pick_ou(map='id:ou_id;name:ou_name',ou_type='Health facility')">
        <input ref="/data/site/facility/ou_name"><label>Facility</label></input>
      </group>
    </repeat>
  </h:body>
</h:html>
"""


class ParseOrgUnitPickerTestCase(SimpleTestCase):
    def test_iaso_picker_with_its_parameters(self):
        picker = parse_org_unit_picker(
            "/data/facility",
            "ex:org.bluesquare.iaso.action.pick_ou(map='id:ou_id;name:ou_name;path:ou_path',ou_type='ESS',limit_root='true')",
        )

        self.assertEqual(
            picker,
            OrgUnitPicker(
                ref="/data/facility",
                action="org.bluesquare.iaso.action.pick_ou",
                fields={"id": "ou_id", "name": "ou_name", "path": "ou_path"},
                ou_types=["ESS"],
                excluded_ou_types=[],
            ),
        )

    def test_other_app_picker_with_excluded_types(self):
        picker = parse_org_unit_picker(
            "/data/facility",
            "coda2bangladesh.action.pick_ou(map='id:facility_id;name:facility_name',"
            "filter_out_ou_types='Village/Para, Stabilization Centre')",
        )

        self.assertEqual(picker.fields, {"id": "facility_id", "name": "facility_name"})
        self.assertEqual(picker.ou_types, [])
        self.assertEqual(picker.excluded_ou_types, ["Village/Para", "Stabilization Centre"])

    def test_another_external_app_is_not_a_picker(self):
        self.assertIsNone(parse_org_unit_picker("/data/photo", "ex:org.example.camera(quality='high')"))


class PrepareFormXmlTestCase(SimpleTestCase):
    def test_lists_the_questions_the_page_answers(self):
        prepared = prepare_form_xml(PICKER_FORM_XML, None)

        self.assertEqual(prepared.barcode_questions, ["/data/card"])
        self.assertEqual([picker.ref for picker in prepared.org_unit_pickers], ["/data/site/facility"])

    def test_only_the_fields_the_picker_fills_lose_readonly(self):
        prepared = prepare_form_xml(PICKER_FORM_XML, None)

        self.assertIn('<bind nodeset="/data/site/facility/ou_id" type="string"/>', prepared.xml)
        self.assertIn('<bind nodeset="/data/site/facility/ou_name" type="string" required="true()"/>', prepared.xml)
        self.assertIn('<bind nodeset="/data/site/facility/note" type="string" readonly="true()"/>', prepared.xml)
        self.assertIn('<bind nodeset="/data/meta/instanceID" type="string" readonly="true()"/>', prepared.xml)


class DescriptorHasOrgUnitPickerTestCase(SimpleTestCase):
    PICK_OU = "ex:org.bluesquare.iaso.action.pick_ou(map='id:ou_id')"

    def descriptor(self, group: dict) -> dict:
        return {"type": "survey", "children": [{"type": "text", "name": "name"}, group]}

    def test_picker_in_a_repeat(self):
        repeat = {"type": "repeat", "name": "sites", "children": [{"type": "group", "intent": self.PICK_OU}]}

        self.assertTrue(descriptor_has_org_unit_picker(self.descriptor(repeat)))

    def test_picker_intent_only_in_the_control(self):
        group = {"type": "group", "control": {"intent": self.PICK_OU}}

        self.assertTrue(descriptor_has_org_unit_picker(self.descriptor(group)))

    def test_no_picker(self):
        other_app = {"type": "group", "intent": "ex:org.example.scanner(mode='qr')"}

        self.assertFalse(descriptor_has_org_unit_picker(self.descriptor(other_app)))
        self.assertFalse(descriptor_has_org_unit_picker(self.descriptor({"type": "group", "name": "plain"})))
        self.assertFalse(descriptor_has_org_unit_picker(None))

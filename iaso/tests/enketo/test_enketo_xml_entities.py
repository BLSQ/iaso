"""Entities declared in the DTD of a submission or form XML are not resolved: the parsed content only comes from the
document itself. Each kind of entity has its own test, checked against every place that parses such XML."""

import io
import os
import tempfile

from defusedxml import DTDForbidden, EntitiesForbidden
from django.test import SimpleTestCase
from lxml import etree

from iaso.api.deduplication.entity_duplicate import _xmlfile_to_element
from iaso.enketo.enketo_xml import (
    extract_xml_instance_from_form_xml,
    inject_instance_id_in_form,
    inject_xml_find_uuid,
    parse_to_structured_dict,
)
from iaso.webforms.submissions import _xml_values, instance_uuid_from_xml
from iaso.webforms.xml import prefill_instance_xml, prepare_form_xml


LOCAL_FILE_CONTENT = "LOCAL_FILE_CONTENT_d41d8cd98f00"
EXPANDED = "a" * 1000  # 10 x 10 x 10

XFORMS_NS = 'xmlns="http://www.w3.org/2002/xforms" xmlns:h="http://www.w3.org/1999/xhtml"'


class XmlEntitiesTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.local_file_path = os.path.join(cls.tmp_dir.name, "local_file.txt")
        with open(cls.local_file_path, "w") as f:
            f.write(LOCAL_FILE_CONTENT)
        cls.dtd_path = os.path.join(cls.tmp_dir.name, "local.dtd")
        with open(cls.dtd_path, "w") as f:
            f.write(f'<!ENTITY from_dtd SYSTEM "file://{cls.local_file_path}">')

        # name -> (DTD declarations, entity reference placed in a field, what must not appear in the output)
        cls.entity_cases = {
            "local file expansion": (
                f'<!ENTITY local_file SYSTEM "file://{cls.local_file_path}">',
                "&local_file;",
                LOCAL_FILE_CONTENT,
            ),
            "local DTD file loaded by a parameter entity": (
                f'<!ENTITY % local_dtd SYSTEM "file://{cls.dtd_path}"> %local_dtd;',
                "&from_dtd;",
                LOCAL_FILE_CONTENT,
            ),
            "nested entities": (
                '<!ENTITY a "aaaaaaaaaa">'
                '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
                '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">',
                "&c;",
                EXPANDED,
            ),
        }

    @classmethod
    def tearDownClass(cls):
        cls.tmp_dir.cleanup()
        super().tearDownClass()

    def submission(self, declarations, reference):
        return (
            f"<!DOCTYPE data [{declarations}]>"
            f'<data id="form" version="1"><field>{reference}</field>'
            "<meta><instanceID>uuid:demo</instanceID></meta></data>"
        ).encode()

    def form_definition(self, declarations, reference):
        return (
            f"<!DOCTYPE h:html [{declarations}]>"
            f"<h:html {XFORMS_NS}><h:head><h:title>t</h:title><model><instance>"
            f'<data id="form"><field>{reference}</field><meta><instanceID/></meta></data>'
            "</instance></model></h:head><h:body/></h:html>"
        ).encode()

    def parse_sites(self):
        """Every place that parses submission or form XML: name -> (parse(xml) -> output, document builder)."""
        return {
            "inject_xml_find_uuid": (
                lambda xml: inject_xml_find_uuid(xml, instance_id=1, version_id="1", user_id=2)[1],
                self.submission,
            ),
            "parse_to_structured_dict": (parse_to_structured_dict, self.submission),
            "extract_xml_instance_from_form_xml": (
                lambda xml: extract_xml_instance_from_form_xml(xml, "demo"),
                self.form_definition,
            ),
            # the form has no instance uuid: "demo" is added so the "rest is still parsed" check holds
            "inject_instance_id_in_form": (
                lambda xml: inject_instance_id_in_form(xml, 42) + "demo",
                self.form_definition,
            ),
            # ODK web-forms page
            "web-forms instance_uuid_from_xml": (instance_uuid_from_xml, self.submission),
            "web-forms _xml_values": (_xml_values, self.submission),
            "web-forms prefill_instance_xml": (
                lambda xml: prefill_instance_xml(xml, "2", org_unit=None),
                self.submission,
            ),
            "web-forms prepare_form_xml": (
                lambda xml: prepare_form_xml(xml, org_unit=None).xml + "demo",
                self.form_definition,
            ),
        }

    def assertEntityNotResolved(self, case):
        """For each parse site, the output must not contain what the entity would bring in, while the rest of the
        document is still parsed. Refusing the whole document is safe too (libxml2 does it for nested entities
        unless `huge_tree` is on). All sites are checked before failing, so a failure lists every site that resolved it."""
        declarations, reference, must_not_appear = self.entity_cases[case]
        resolved_by = []
        for site, (parse, build_xml) in self.parse_sites().items():
            try:
                output = parse(build_xml(declarations, reference))
            except etree.XMLSyntaxError:
                continue

            text = output.decode() if isinstance(output, bytes) else str(output)
            self.assertIn("demo", text, f"{case}: {site} must still parse the rest of the document")
            if must_not_appear in text:
                resolved_by.append(site)
        self.assertEqual(resolved_by, [], f"{case}: entity resolved by {resolved_by}")

    def assertEntityDuplicateRefuses(self, case):
        declarations, reference, _ = self.entity_cases[case]
        with self.assertRaises((EntitiesForbidden, DTDForbidden), msg=f"{case}: entity deduplication must refuse it"):
            _xmlfile_to_element(io.BytesIO(self.submission(declarations, reference)))

    def test_local_file_expansion(self):
        self.assertEntityNotResolved("local file expansion")
        self.assertEntityDuplicateRefuses("local file expansion")

    def test_local_dtd_file_loaded_by_a_parameter_entity(self):
        self.assertEntityNotResolved("local DTD file loaded by a parameter entity")
        self.assertEntityDuplicateRefuses("local DTD file loaded by a parameter entity")

    def test_nested_entities(self):
        self.assertEntityNotResolved("nested entities")
        self.assertEntityDuplicateRefuses("nested entities")

    def test_comments_and_processing_instructions_are_skipped(self):
        submission = (
            b"<data><!-- note --><?pi x?><field>v</field><meta><instanceID>uuid:demo</instanceID></meta></data>"
        )
        form = (
            f"<h:html {XFORMS_NS}><h:head><model><instance>"
            "<data><!-- note --><?pi x?><field>v</field><meta><instanceID/></meta></data>"
            "</instance></model></h:head></h:html>"
        ).encode()

        self.assertEqual(
            parse_to_structured_dict(submission),
            {"data": {"field": "v", "meta": {"instanceID": "uuid:demo"}}},
        )
        self.assertEqual(
            extract_xml_instance_from_form_xml(form, "demo"),
            b'<data xmlns:jr="http://openrosa.org/javarosa" xmlns:orx="http://openrosa.org/xforms">'
            b"<field>v</field><meta><instanceID>uuid:demo</instanceID></meta></data>",
        )

    def test_predefined_entities_character_references_and_emoji_still_decoded(self):
        xml = (
            b"<data><name>a &lt; b &amp; c &#233;t&#233;</name><color>&#55357;&#57313;Yellow</color>"
            b"<meta><instanceID>uuid:demo</instanceID></meta></data>"
        )

        parsed = parse_to_structured_dict(xml)
        _, new_xml = inject_xml_find_uuid(xml, instance_id=1, version_id="1", user_id=2)

        self.assertEqual(parsed["data"]["name"], "a < b & c été")
        self.assertEqual(parsed["data"]["color"], "\U0001f7e1Yellow")
        self.assertIn("<name>a &lt; b &amp; c été</name>", new_xml.decode())
        self.assertEqual(_xmlfile_to_element(io.BytesIO(xml)).find("name").text, "a < b & c été")

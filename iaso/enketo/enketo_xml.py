import unicodedata

from django.utils.functional import SimpleLazyObject
from django.utils.translation import gettext as _
from lxml import etree  # type: ignore
from lxml.etree import XMLParser

from iaso.utils.emoji import fix_emoji


def submission_xml_parser() -> XMLParser:
    """lxml parser for submission and form XML.

    Entities declared in a DTD are left as they are and the DTD is not loaded: ODK clients never send one, and the
    parsed content must only come from the document itself. `huge_tree` stays on for large submissions, `recover`
    matches what BeautifulSoup does when flattening.
    """
    return XMLParser(recover=True, resolve_entities=False, no_network=True, load_dtd=False, huge_tree=True)


ENKETO_FORM_ID_SEPARATOR = "-"

# parent1_ou_* up to parent9_ou_*
MAX_PARENTS = 9

ORG_UNIT_INJECTABLE_QUESTION_NAMES = [
    "current_ou_id",
    "current_ou_name",
    "current_ou_type_id",
    "current_ou_type_name",
    "current_ou_is_root",
    "current_ou_group_ids",
    "current_ou_group_names",
    "serie_id",
    "trypelim_profile",
]

for parent_index in range(1, MAX_PARENTS + 1):
    ORG_UNIT_INJECTABLE_QUESTION_NAMES.append(f"parent{parent_index}_ou_id")
    ORG_UNIT_INJECTABLE_QUESTION_NAMES.append(f"parent{parent_index}_ou_name")
    ORG_UNIT_INJECTABLE_QUESTION_NAMES.append(f"parent{parent_index}_ou_type_id")
    ORG_UNIT_INJECTABLE_QUESTION_NAMES.append(f"parent{parent_index}_ou_type_name")
    ORG_UNIT_INJECTABLE_QUESTION_NAMES.append(f"parent{parent_index}_ou_is_root")
    ORG_UNIT_INJECTABLE_QUESTION_NAMES.append(f"parent{parent_index}_ou_group_ids")
    ORG_UNIT_INJECTABLE_QUESTION_NAMES.append(f"parent{parent_index}_ou_group_names")


def deep_getattr(obj, attr, default=None):
    for part in attr.split("."):
        obj = getattr(obj, part, default)
        if obj is default:
            return default
    return obj


def group_name_token(name):
    # selected() splits on spaces: turn any whitespace (tabs, nbsp, ...) into "_" so each group stays one token,
    # NFC so "é" matches whatever way it was typed, "_" for blank names to keep names aligned with the ids
    return "_".join(unicodedata.normalize("NFC", name or "").split()) or "_"


def substitutions_in_form(lazy_values, question_names):
    """Only compute (and query) the values of the questions the form has"""
    substitutions = {}
    for question_name, value in lazy_values.items():
        if question_name in question_names:
            substitutions[f".//{question_name}"] = value()
    return substitutions


def org_unit_substitutions(org_unit, prefix, question_names):
    # a single query shared by group_ids and group_names, only done when the form uses one of them
    groups = SimpleLazyObject(lambda: list(org_unit.groups.order_by("id").values_list("id", "name")))
    # lazy so a value that hits the db (or will later) is only computed when the form uses it
    lazy_values = {
        f"{prefix}id": lambda: org_unit.id,
        f"{prefix}name": lambda: org_unit.name,
        f"{prefix}type_id": lambda: org_unit.org_unit_type_id or "",
        f"{prefix}type_name": lambda: deep_getattr(org_unit, "org_unit_type.name", ""),
        f"{prefix}is_root": lambda: "0" if org_unit.parent_id else "1",
        # space separated, like a select_multiple answer, so the values can be used with selected() in the form
        f"{prefix}group_ids": lambda: " ".join(str(group_id) for group_id, _ in groups),
        f"{prefix}group_names": lambda: " ".join(group_name_token(name) for _, name in groups),
    }
    return substitutions_in_form(lazy_values, question_names)


def max_parent_index(question_names):
    """The deepest parent the questions use (2 for parent2_ou_name), 0 if none"""
    return max(
        (
            parent_index
            for parent_index in range(1, MAX_PARENTS + 1)
            if any(question_name.startswith(f"parent{parent_index}_ou_") for question_name in question_names)
        ),
        default=0,
    )


def build_substitutions(instance, question_names=ORG_UNIT_INJECTABLE_QUESTION_NAMES):
    substitutions = {}
    if instance and instance.org_unit:
        substitutions = org_unit_substitutions(instance.org_unit, "current_ou_", question_names)

        # walk up the parents only as far as the questions use them
        last_parent_index = max_parent_index(question_names)
        parent = instance.org_unit.parent if last_parent_index else None
        parent_index = 1
        while parent:
            substitutions.update(org_unit_substitutions(parent, f"parent{parent_index}_ou_", question_names))

            parent = parent.parent if parent_index < last_parent_index else None
            parent_index += 1

    if instance and instance.json:
        if instance.json.get("serie_id"):
            substitutions[".//serie_id"] = instance.json.get("serie_id")
        if instance.json.get("trypelim_profile"):
            substitutions[".//trypelim_profile"] = instance.json.get("trypelim_profile")
        if instance.json.get("infection_location_village_name"):
            substitutions[".//infection_location_village_name"] = _("<You don't need to fill in this field>")

    return substitutions


def inject_instance_id_in_form(xml_str, instance_id):
    root = etree.fromstring(xml_str, parser=submission_xml_parser())
    root.set("iasoInstance", str(instance_id))

    head = root[0]
    model = next(c for c in head if c.tag == "{http://www.w3.org/2002/xforms}model")
    instance = next(c for c in model if c.tag == "{http://www.w3.org/2002/xforms}instance")
    data = next(c for c in instance if c.tag == "{http://www.w3.org/2002/xforms}data")

    instance_id_tags = [c for c in data if c.tag == "iasoInstanceId"]
    if len(instance_id_tags) > 0:
        instance_id_tags[0].text = str(instance_id)
    else:
        instance_id_tag = etree.Element("iasoInstanceId")
        instance_id_tag.text = str(instance_id)
        data.set("iasoInstance", str(instance_id))

    # Get the default namespace
    default_ns = root.nsmap[None]  # None gives the default namespace URI

    # Find all <bind> nodes in the default namespace
    bind_nodes = root.findall(f".//{{{default_ns}}}bind")

    for bind in bind_nodes:
        question_name = bind.get("nodeset").split("/")[-1]
        # modify only "injectables" to have the same behavior as an hidden, avoid "calculation" to overwrite the injected values
        if question_name in ORG_UNIT_INJECTABLE_QUESTION_NAMES:
            calculate_expression = bind.get("calculate", "") or ""
            # if trivial expression like a constant no reference to another variable or function call
            if "$" not in calculate_expression and "(" not in calculate_expression:
                # print("deleting ", question_name, bind.get("calculate"))
                del bind.attrib["calculate"]

    instance_xml = etree.tostring(root, pretty_print=False, encoding="UTF-8")
    return instance_xml.decode("utf-8")


def to_xforms_xml(form, download_url, manifest_url, version, md5checksum, new_form_id=None):
    # create XML
    ns = {"xmlns": "http://openrosa.org/xforms/xformsList"}
    root = etree.Element("xforms", ns)

    xform = etree.Element("xform")
    root.append(xform)
    form_id = etree.Element("formID")
    if new_form_id is not None:
        form_id.text = new_form_id
    else:
        form_id.text = (
            form.form_id
            + ENKETO_FORM_ID_SEPARATOR
            + str(form.id)
            + ENKETO_FORM_ID_SEPARATOR
            + str(form.latest_version.version_id)
        )

    xform.append(form_id)

    form_name = etree.Element("name")
    form_name.text = form.name
    xform.append(form_name)

    form_version = etree.Element("version")
    form_version.text = version
    xform.append(form_version)

    form_hash = etree.Element("hash")
    form_hash.text = "md5:" + md5checksum
    xform.append(form_hash)

    form_description = etree.Element("descriptionText")
    form_description.text = form.name
    xform.append(form_description)

    form_url = etree.Element("downloadUrl")
    form_url.text = download_url
    xform.append(form_url)

    if manifest_url:
        form_url = etree.Element("manifestUrl")
        form_url.text = manifest_url
        xform.append(form_url)

    xforms_xml = etree.tostring(root, pretty_print=False, encoding="UTF-8")
    return xforms_xml.decode("utf-8")


def extract_xml_instance_from_form_xml(form_version_xml, instance_uuid):
    lxml_parser = submission_xml_parser()
    xml_str = form_version_xml.decode("utf-8")

    root = etree.fromstring(fix_emoji(xml_str), parser=lxml_parser)
    # Get the default namespace URI
    default_ns_uri = root.nsmap.get(None)

    # Use the default namespace in XPath
    if default_ns_uri:
        namespaces = {"d": default_ns_uri}  # Assign 'd' as a prefix
        data_node = root.xpath(".//d:data", namespaces=namespaces)
    else:
        data_node = root.xpath(".//data")  # No default namespace

    data_node = data_node[0]

    # make a copy the data_node and adjust namespaces

    new_nsmap = {"jr": "http://openrosa.org/javarosa", "orx": "http://openrosa.org/xforms"}

    new_data_node = etree.Element("data", nsmap=new_nsmap)

    new_data_node.attrib.update(data_node.attrib)

    # elements only: comments, processing instructions and unresolved entity references have no tag to rename
    for child in list(data_node.iterchildren(tag=etree.Element)):
        # Remove the namespace from each tag (strip namespace)
        child.tag = etree.QName(child).localname
        for subchild in child.iterdescendants(tag=etree.Element):
            subchild.tag = etree.QName(subchild).localname
        new_data_node.append(child)

    # Create <meta> and <instanceID> nodes
    instance_id_tag = new_data_node.find(".//meta/instanceID")
    instance_id_tag.text = f"uuid:{instance_uuid}"

    instance_xml = etree.tostring(new_data_node, encoding="UTF-8", pretty_print=False)
    return instance_xml


# we still use lxml.etree and not xml.etree because the latter seems to drop the namespace attribute by default
def inject_xml_find_uuid(instance_xml, instance_id, version_id, user_id, instance=None) -> tuple[str, bytes]:
    """ "Inject the attribute in different place in the xml
    Return the uuid found in the xml
    """
    lxml_parser = submission_xml_parser()
    xml_str = instance_xml.decode("utf-8")
    #  Get the instanceID (uuid) from the //meta/instanceID
    #  We have an uuid on instance. but it seems not always filled?
    root = etree.fromstring(fix_emoji(xml_str), parser=lxml_parser)

    meta_tag = root.find(".//meta")
    if meta_tag is None:
        meta_tag = etree.SubElement(root, "meta")

    instance_id_tag = root.find(".//meta/instanceID")
    if instance_id_tag is not None and instance_id_tag.text:
        instance_uuid = instance_id_tag.text.replace("uuid:", "")
    else:
        if instance is None or not instance.uuid:
            raise ValueError("XML or Instance UUID missing.")
        # fallback to Instance uuid
        instance_uuid = str(instance.uuid)
        if instance_id_tag is None:
            instance_id_tag = etree.SubElement(meta_tag, "instanceID")
        instance_id_tag.text = f"uuid:{instance_uuid}"

    root.attrib["version"] = str(version_id)
    root.attrib["iasoInstance"] = str(instance_id)
    # inject the editUserID in the meta of the xml to allow attributing Modification to the user
    edit_user_id_tag = root.find(".//meta/editUserID")
    if edit_user_id_tag is None:
        edit_user_id_tag = etree.SubElement(meta_tag, "editUserID")
    edit_user_id_tag.text = str(user_id)

    # the injectable questions of the form, so only what it uses is queried
    question_names_to_include = [
        question_name
        for question_name in ORG_UNIT_INJECTABLE_QUESTION_NAMES
        if root.xpath(f"boolean(.//*[local-name() = '{question_name}'])")
    ]
    substitutions = build_substitutions(instance, question_names_to_include)

    for xpath, value in substitutions.items():
        node = root.xpath(xpath)
        if node and instance:
            node[0].text = str(value)

    new_xml = etree.tostring(root, encoding="UTF-8", pretty_print=False)

    return instance_uuid, new_xml


def parse_to_structured_dict(instance_xml):
    lxml_parser = submission_xml_parser()
    xml_str = instance_xml.decode("utf-8")
    root = etree.fromstring(fix_emoji(xml_str), parser=lxml_parser)

    def strip_ns(tag):
        return tag.split("}", 1)[-1] if "}" in tag else tag

    def elem_to_dict(elem):
        node = {}

        # merge attributes
        for k, v in elem.attrib.items():
            node["_" + strip_ns(k)] = v

        # handle children
        # elements only: comments, processing instructions and unresolved entity references are skipped
        children = list(elem.iterchildren(tag=etree.Element))
        if children:
            grouped = {}
            for child in children:
                tag = strip_ns(child.tag)
                grouped.setdefault(tag, []).append(elem_to_dict(child))
            for k, v in grouped.items():
                node[k] = v if len(v) > 1 else v[0]
        else:
            text = (elem.text or "").strip()
            if text:
                return text  # leaf node with text only

        return node

    return {strip_ns(root.tag): elem_to_dict(root)}


def collect_values(data):
    result = []

    def recurse(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if not k.startswith("_"):
                    recurse(v)
        elif isinstance(obj, list):
            for v in obj:
                recurse(v)
        elif isinstance(obj, str):
            result.append(obj)

    recurse(data)
    return result

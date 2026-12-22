import { JSONValue } from 'Iaso/domains/instances/utils/jsonLogicParse';
import { ScaleThreshold } from '../../../components/LegendBuilder/types';

type FeatureFlag = {
    id: number;
    name: string;
    code: string;
    description: string;
    created_at: number;
    updated_at: number;
};

type Project = {
    id: number;
    name: string;
    app_id: string;
    feature_flags: FeatureFlag[];
    created_at: string;
    updated_at: string;
    needs_authentication: boolean;
    color?: string;
};

type FormOrgUnitType = {
    id: number;
    depth: number;
    name: string;
    created_at: string;
    updated_at: string;
    sub_unit_types: FormOrgUnitType[];
};

// xml-external is not rendered as a file. background-audio is shown like audio.

// https://xlsform.org/en/#question-types
export type FieldType =
    | 'integer'
    | 'decimal'
    | 'range'
    | 'text'
    | 'select one'
    | 'select multiple'
    | 'select_one'
    | 'select_multiple'
    | 'select_one_from_file'
    | 'select_multiple_from_file'
    | 'select all that apply'
    | 'select_all_that_apply'
    | 'rank'
    | 'note'
    | 'geopoint'
    | 'geotrace'
    | 'geoshape'
    | 'date'
    | 'time'
    | 'dateTime'
    | 'start'
    | 'end'
    | 'image'
    | 'audio'
    | 'photo'
    | 'background-audio'
    | 'video'
    | 'file'
    | 'barcode'
    | 'calculate'
    | 'acknowledge'
    | 'hidden'
    | 'xml-external'
    | 'deviceid'
    | 'subscriberid'
    | 'simserial'
    | 'phonenumber'
    | 'group'
    | 'repeat'
    | 'boolean';

export type PossibleField = {
    label: string;
    name: string;
    type: FieldType;
    fieldKey: string;
    is_latest?: boolean;
};
export type ChildrenDescriptor = {
    label: string;
    name: string;
    type: FieldType;
    children: ChildrenDescriptor[];
};

export type FormDropdown = {
    value: number;
    label: string;
};

export type Form = {
    id: number;
    name: string;
    form_id: string;
    device_field: string;
    location_field: string;
    org_unit_types: FormOrgUnitType[];
    org_unit_type_ids: number[];
    org_unit_groups: { id: number; name: string }[];
    org_unit_group_ids: number[];
    projects: Project[];
    project_ids: number[];
    period_type: 'MONTH' | 'QUARTER' | 'SIX_MONTH' | 'YEAR' | null;
    single_per_period: boolean;
    periods_before_allowed: number;
    periods_after_allowed: number;
    promptness_grace_period_days?: number | null;
    latest_form_version?: {
        id: number;
        version_id: string;
        file: string | null;
        xls_file: string | null;
        created_at: string;
        updated_at: string;
    } | null;
    instances_count?: number;
    instance_updated_at: string;
    created_at: string;
    updated_at: string;
    deleted_at: string;
    derived: boolean;
    label_keys: string[];
    non_pii_fields?: string[] | null;
    summary_fields?: string[] | null;
    possible_fields: PossibleField[];
    legend_threshold: ScaleThreshold;
    has_mappings: boolean;
};

export type FormDescriptor = {
    default_language: string;
    id_string: string;
    name: string;
    title: string;
    version: string;
    type: string;
    children: ChildrenDescriptor[];
};

export type FormAttachment = {
    id: number;
    name: string;
    file: string;
    file_size?: number | null;
    md5: string;
    form_id: number;
    created_at: number;
    updated_at: number;
};
export type AttachmentFileType = 'image' | 'document' | 'audio' | 'video';
export type FormAttachmentsCounts = Record<AttachmentFileType | 'all', number>;
export type FormParams = {
    formId: string;
    tab?: string;
    attachmentsOrder?: string;
    attachmentsPageSize?: string;
    attachmentsPage?: string;
    search?: string;
    fileType?: AttachmentFileType;
    createdIn?: string;
    predefinedFiltersOrder?: string;
    predefinedFiltersPageSize?: string;
    predefinedFiltersPage?: string;
};

export type FormPredefinedFilter = {
    id: number;
    form_id: number;
    name: string;
    short_name: string;
    json_logic: JSONValue;
    created_at: number;
    updated_at: number;
};
export type FormPredefinedFilterForm = {
    name?: string;
    short_name?: string;
    json_logic?: JSONValue;
};
type PeriodType =
    | 'NO_PERIOD'
    | 'MONTH'
    | 'QUARTER'
    | 'QUARTER_NOV'
    | 'SIX_MONTH'
    | 'YEAR'
    | 'FINANCIAL_NOV'
    | null;

type ChangeRequestModeType = 'CR_MODE_NONE' | 'CR_MODE_IF_REFERENCE_FORM';

// Values of the form detail page, managed by formik
export type FormValues = {
    id: number | null;
    name: string;
    short_name: string;
    depth: number | null;
    org_unit_type_ids: number[];
    org_unit_group_ids: number[];
    project_ids: number[];
    period_type: PeriodType | undefined;
    derived: boolean;
    single_per_period: boolean | null;
    periods_before_allowed: number;
    periods_after_allowed: number;
    promptness_grace_period_days?: number | null;
    track_promptness: boolean;
    device_field: string;
    location_field: string;
    possible_fields: PossibleField[];
    label_keys: string[];
    non_pii_fields: string[] | null;
    summary_fields: string[];
    legend_threshold?: ScaleThreshold | null;
    change_request_mode: ChangeRequestModeType;
    validation_workflow?: number | null;
};

export type FormWritePayload = Omit<
    FormValues,
    'possible_fields' | 'track_promptness'
>;
export type FormsParams = {
    pageSize: string;
    order: string;
    page: string;
    search?: string;
    showDeleted?: string;
    onlyDeleted?: string;
    planning?: string;
    projectsIds?: string;
    orgUnitTypeIds?: string;
    validationWorkflowIds?: string;
    fields?: string;
    orgUnitId: string;
};

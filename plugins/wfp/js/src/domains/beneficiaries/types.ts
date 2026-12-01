import { DropdownOptions } from 'Iaso/types/utils';

export type Step = {
    id: number;
    assistance_type: string;
    quantity_given: number;
    ration_size: string | null;
    instance_id: number | null;
};

export type Visit = {
    id: number;
    number: number;
    date: string | null;
    org_unit_id: number | null;
    org_unit_name: string | null;
    muac_size: string | null;
    whz_color: string | null;
    oedema: number | null;
    entry_point: string | null;
    // Bangladesh only: what is noticed about the beneficiary at the visit
    status: 'sc' | 'phc' | 'no_weight_gain' | null;
    // the next visit planned at this visit (YYYY-MM-DD)
    next_visit_date: string | null;
    instance_id: number | null;
    steps: Step[];
};

export type Journey = {
    id: number;
    nutrition_programme: string | null;
    programme_type: string | null;
    physiology_status: string | null;
    admission_type: string | null;
    admission_criteria: string | null;
    start_date: string | null;
    end_date: string | null;
    exit_type: string | null;
    instance_id: number | null;
    visits: Visit[];
};

export type Beneficiary = {
    id: number;
    entity_id: number;
    progress_id: string | null;
    uuid: string;
    entity_type_id: number;
    entity_type_name: string;
    gender: string | null;
    birth_date: string;
    journeys_count: number;
    visits_count: number;
    last_visit_date: string | null;
    journeys: Journey[];
};

export type Filters = {
    entity_type?: string;
    programme?: string;
    org_unit_group?: string;
    facility?: string;
    search?: string;
    visit_date_after?: string;
    visit_date_before?: string;
    category?: BeneficiaryCategory;
    // Beneficiary Extraction page only: `referral` is one of the referrals of `programme`
    home_visit?: string;
    referral?: string;
};

// new admitted / existing followups: admitted / followed up in the visit period
export type BeneficiaryCategory = 'new_admissions' | 'existing_followups';

export type Params = Filters & {
    accountId?: string;
    order?: string;
    pageSize?: string;
    page?: string;
};

export type BeneficiaryOptions = {
    entity_types: DropdownOptions<number>[];
    programmes: DropdownOptions<string>[];
    categories: DropdownOptions<BeneficiaryCategory>[];
    org_unit_groups: DropdownOptions<number>[];
    // the home visits of a programme (null: of all the programmes)
    home_visits: (DropdownOptions<string> & { programme: string | null })[];
    // the referrals of each programme having some, as configured by the API
    referrals: Record<string, DropdownOptions<string>[]>;
};

export type ExportKind = 'coda' | 'raw' | 'eligible';

export type FacilityOptions = {
    facilities: DropdownOptions<number>[];
};

// A field of a submission: its path in the JSON (e.g. "household/size") and its value
export type SubmissionRow = {
    key: string;
    value: string | number | boolean | null;
};

export type Submission = {
    id: number;
    form_name: string | null;
    form_id: string | null;
    org_unit_name: string | null;
    source_created_at: string | null;
    created_at: string | null;
    updated_at: string | null;
    deleted: boolean;
};

export type SubmissionFields = {
    submission: Submission;
    rows: SubmissionRow[];
};

export type BeneficiaryDetails = {
    entity: {
        id: number;
        uuid: string;
        entity_type_name: string | null;
        created_at: string | null;
        deleted_at: string | null;
        reference_submission_id: number | null;
    };
    beneficiary: {
        gender: string | null;
        birth_date: string | null;
        guidelines: string | null;
    } | null;
    attributes: SubmissionRow[];
    submissions: (Submission & { rows: SubmissionRow[] })[];
};

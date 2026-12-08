export type History = {
    id: number;
    level: string;
    created_at: string;
    updated_at: string;
    status:
        | 'ACCEPTED'
        | 'REJECTED'
        | 'SKIPPED'
        | 'UNKNOWN'
        | 'NEW_VERSION'
        | 'SUBMISSION';
    updated_by: string;
    created_by: string;
    comment?: string;
    node_template_slug: string;
};
export type NextTasks = {
    id: number;
    name: string;
    node_template_slug: string;
    user_roles?: Array<{ id: number; name: string }>;
};
export type NextByPass = {
    slug: string;
    name: string;
    user_roles?: Array<{ id: number; name: string }>;
};

export type TimelineRequiredRole = {
    id: number;
    name: string;
    /** Active users of the account holding the role */
    user_count: number;
};

export type Timeline = {
    id: number;
    name: string;
    node_template_slug: string;
    comment?: string;
    updated_at: string;
    created_at: string;
    status?:
        | 'ACCEPTED'
        | 'UNKNOWN'
        | 'REJECTED'
        | 'SKIPPED'
        | 'NEW_VERSION'
        | 'SUBMISSION';
    updated_by?: string;
    updated_by_id?: number | null;
    /** Roles of the step held by the user who completed it */
    updated_by_roles?: Array<{ id: number; name: string }>;
    type: 'NEXT_BYPASS' | 'TIMELINE' | 'NEXT_STEP';
    user_can_do_actions: boolean;
    order: number;
    required_roles?: TimelineRequiredRole[];
};

export type ValidationNodeRetrieveResponseSubmission = {
    created_at: string;
    created_by: string;
    next_created_at?: string;
    general_validation_status: 'APPROVED' | 'REJECTED' | 'PENDING';
    active_steps: number;
    timeline: Timeline[];
};

export type ValidationNodeRetrieveResponse = {
    workflow: string;
    /** Values of the form's label keys, e.g. a reference number */
    display_name?: string | null;
    total_steps: number;
    validation_status: 'APPROVED' | 'REJECTED' | 'PENDING';
    submissions?: ValidationNodeRetrieveResponseSubmission[];
};

export type ValidationNodeCompleteBody = {
    comment?: string;
    approved?: boolean;
};

export type ValidationNodeCompleteByPassBody = {
    node: string;
    comment?: string;
    approved?: boolean;
};

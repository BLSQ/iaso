import {
    Timeline,
    ValidationNodeRetrieveResponse,
} from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';

export type StepState =
    | 'approved'
    | 'rejected'
    | 'skipped'
    | 'pending'
    | 'notStarted';

export type ValidationStep = {
    /** The timeline item the step comes from (validation node or next step template) */
    item: Timeline;
    state: StepState;
    /** The current user can complete the step */
    canAct: boolean;
};

const getStepState = (item: Timeline): StepState => {
    if (item.type !== 'TIMELINE') {
        return 'notStarted';
    }
    switch (item.status) {
        case 'ACCEPTED':
            return 'approved';
        case 'REJECTED':
            return 'rejected';
        case 'SKIPPED':
            return 'skipped';
        case 'UNKNOWN':
            // created, waiting for a decision
            return 'pending';
        default:
            // SUBMISSION / NEW_VERSION mark a (re)submission, not a step: the
            // API leaves them out of the timeline
            return 'notStarted';
    }
};

/**
 * Steps of the latest version of the submission, last step first: the chain
 * reads from the top (where the submission is heading) to the bottom (where it
 * started).
 */
export const getValidationSteps = (
    data?: ValidationNodeRetrieveResponse,
): ValidationStep[] => {
    const latest = data?.submissions?.[0];
    if (!latest) {
        return [];
    }
    return [...latest.timeline]
        .sort((a, b) => b.order - a.order)
        .map(item => ({
            item,
            state: getStepState(item),
            canAct: item.user_can_do_actions,
        }));
};

/** Position of the step the submission is waiting on, when it is pending */
export const getCurrentStepOrder = (
    steps: ValidationStep[],
): number | undefined => {
    const pendingOrders = steps
        .filter(step => step.state === 'pending')
        .map(step => step.item.order);
    return pendingOrders.length ? Math.min(...pendingOrders) : undefined;
};

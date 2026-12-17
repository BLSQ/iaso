import moment from 'moment';
import { ValidationNodeRetrieveResponse } from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';
import { canValidate } from 'Iaso/domains/validationWorkflowsConfiguration/utils';

export type PendingDecision = {
    /** Id of the pending validation node, the one the decision completes */
    nodeId: number;
    stepName: string;
    /** Position of the step in the workflow, 1-based */
    order: number;
    totalSteps: number;
    pendingForDays: number;
    /** The previous version of the submission was rejected */
    resubmittedAfterRejection: boolean;
    /** ...and the current user is the one who rejected it */
    rejectedByCurrentUser: boolean;
};

/**
 * The decision waiting on the current user, if any: a pending step of the latest
 * version of the submission that the user is allowed to complete.
 */
export const getPendingDecision = (
    data?: ValidationNodeRetrieveResponse,
    currentUserId?: number,
    now: moment.Moment = moment(),
): PendingDecision | undefined => {
    // submissions come newest first
    const [latest, previous] = data?.submissions ?? [];
    if (!data || latest?.general_validation_status !== 'PENDING') {
        return undefined;
    }
    const node = latest.timeline.find(
        item => item.type === 'TIMELINE' && canValidate(item),
    );
    if (!node) {
        return undefined;
    }
    const resubmittedAfterRejection =
        previous?.general_validation_status === 'REJECTED';
    const rejection = resubmittedAfterRejection
        ? previous.timeline.find(item => item.status === 'REJECTED')
        : undefined;
    return {
        nodeId: node.id,
        stepName: node.name,
        order: node.order,
        totalSteps: data.total_steps,
        pendingForDays: Math.max(now.diff(moment(node.created_at), 'days'), 0),
        resubmittedAfterRejection,
        rejectedByCurrentUser:
            currentUserId !== undefined &&
            rejection?.updated_by_id === currentUserId,
    };
};

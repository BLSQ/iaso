import { useMemo } from 'react';
import { IntlMessage, useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../messages';
import { Instance } from '../../types/instance';
import {
    getCurrentStepOrder,
    getValidationSteps,
} from '../ValidationWorkflow/steps/validationStepsUtils';
import { useSubmissionValidation } from '../ValidationWorkflow/useSubmissionValidation';
import { RailRowTone } from './RailRow';

const unavailableMessages: Record<string, IntlMessage> = {
    moduleDisabled: MESSAGES.notActivated,
    missingPermissions: MESSAGES.restricted,
};

const finalStatusMessages: Record<string, IntlMessage> = {
    APPROVED: MESSAGES.approved,
    REJECTED: MESSAGES.rejected,
};

// green once approved, red once rejected
const statusTones: Record<string, RailRowTone> = {
    APPROVED: 'success',
    REJECTED: 'error',
};

/**
 * Summary of the validation row of the rail, when collapsed: the step the
 * submission waits on ("Step 2 of 3"), its final status, or why the workflow
 * is unavailable. The full explanation lives in the body of the row.
 */
export const useValidationRailRow = (
    currentInstance: Instance,
    showValidation: boolean,
): { state?: string; tone: RailRowTone; defaultExpanded: boolean } => {
    const { formatMessage } = useSafeIntl();
    const { availability, data } = useSubmissionValidation(currentInstance.id);
    const currentStepOrder = useMemo(
        () => getCurrentStepOrder(getValidationSteps(data)),
        [data],
    );

    if (availability !== 'available') {
        return {
            state: formatMessage(unavailableMessages[availability]),
            tone: 'muted',
            defaultExpanded: showValidation,
        };
    }
    const status = data?.validation_status ?? '';
    const finalStatus = finalStatusMessages[status];
    let state: string | undefined;
    if (currentStepOrder !== undefined && data) {
        state = formatMessage(MESSAGES.stepOfTotal, {
            order: `${currentStepOrder}`,
            total: `${data.total_steps}`,
        });
    } else if (finalStatus) {
        state = formatMessage(finalStatus);
    }
    return {
        state,
        tone: statusTones[status] ?? 'info',
        // the only row open by default, when the submission follows a workflow
        defaultExpanded: showValidation || Boolean(currentInstance.workflow),
    };
};

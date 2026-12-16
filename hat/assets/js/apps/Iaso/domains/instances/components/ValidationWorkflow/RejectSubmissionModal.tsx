import React, { FunctionComponent } from 'react';
import { useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../messages';
import { StepDecisionModal, StepTarget } from './StepDecisionModal';
import { useRejectExplanation } from './useRejectExplanation';

export type RejectTarget = StepTarget;

type Props = RejectTarget & {
    closeDialog: () => void;
};

/** Reject a validation step, with the reason required */
export const RejectSubmissionModal: FunctionComponent<Props> = props => {
    const { formatMessage } = useSafeIntl();
    const { title, explanation } = useRejectExplanation(
        props.instanceId,
        props.stepOrder,
    );
    return (
        <StepDecisionModal
            {...props}
            approved={false}
            id="reject-submission"
            title={title}
            explanation={explanation}
            commentLabel={formatMessage(MESSAGES.reasonForRejection)}
            commentRequired
            visibility={formatMessage(MESSAGES.rejectionVisibility)}
            confirmLabel={formatMessage(MESSAGES.rejectSubmission)}
        />
    );
};

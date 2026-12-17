import React, { FunctionComponent } from 'react';
import { useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../messages';
import { StepDecisionModal, StepTarget } from './StepDecisionModal';

type Props = StepTarget & {
    closeDialog: () => void;
};

/** Approve a validation step with a comment, which is optional */
export const ApproveStepModal: FunctionComponent<Props> = props => {
    const { formatMessage } = useSafeIntl();
    return (
        <StepDecisionModal
            {...props}
            approved
            id="approve-step"
            title={formatMessage(MESSAGES.approveStep, {
                order: `${props.stepOrder}`,
            })}
            commentLabel={formatMessage(MESSAGES.comment)}
            commentRequired={false}
            confirmLabel={formatMessage(MESSAGES.approve)}
        />
    );
};

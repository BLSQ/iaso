import React, { FunctionComponent } from 'react';
import CheckIcon from '@mui/icons-material/Check';
import Box from '@mui/material/Box/Box';
import { useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../../messages';
import { RejectStepButton } from '../RejectStepButton';
import { useCompleteNode } from '../useSaveNode';
import { ValidateButton } from '../ValidateButton';
import { ValidateNodeApproveByPassModal } from '../ValidationModal';

const actionsStyle = { display: 'flex', gap: 1, mt: 1.25, flexWrap: 'wrap' };

type StepProps = {
    instanceId: number;
    stepOrder: number;
};

/** Approve in one click, reject with a required comment */
export const PendingStepActions: FunctionComponent<
    StepProps & { nodeId: number }
> = ({ instanceId, nodeId, stepOrder }) => {
    const { formatMessage } = useSafeIntl();
    const { mutate: complete, isLoading } = useCompleteNode(instanceId, nodeId);
    return (
        <Box sx={actionsStyle}>
            <ValidateButton
                startIcon={<CheckIcon />}
                onClick={() => complete({ approved: true })}
                disabled={isLoading}
                buttonText={formatMessage(MESSAGES.approve)}
            />
            <RejectStepButton
                size="small"
                disabled={isLoading}
                instanceId={instanceId}
                nodeId={nodeId}
                stepOrder={stepOrder}
            />
        </Box>
    );
};

/** A later step the user can take now, skipping the steps before it */
export const BypassStepActions: FunctionComponent<
    StepProps & { nodeSlug: string }
> = ({ instanceId, nodeSlug, stepOrder }) => {
    const { formatMessage } = useSafeIntl();
    return (
        <Box sx={actionsStyle}>
            <ValidateNodeApproveByPassModal
                instanceId={instanceId}
                nodeSlug={nodeSlug}
                iconProps={{ buttonText: formatMessage(MESSAGES.approve) }}
            />
            <RejectStepButton
                size="small"
                instanceId={instanceId}
                nodeSlug={nodeSlug}
                stepOrder={stepOrder}
            />
        </Box>
    );
};

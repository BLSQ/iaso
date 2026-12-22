import React, { FunctionComponent } from 'react';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../../messages';
import { BypassStepActions, PendingStepActions } from './StepActions';
import { StepActor } from './StepActor';
import { StepComment } from './StepComment';
import { StepRoles } from './StepRoles';
import { StepStatus } from './StepStatus';
import { ValidationStep } from './validationStepsUtils';

const DONE_STATES = ['approved', 'rejected', 'skipped'];

/**
 * Text of a step: its name and state, then who did it and their comment, or
 * who can do it
 */
export const StepContent: FunctionComponent<{
    step: ValidationStep;
    instanceId: number;
}> = ({ step, instanceId }) => {
    const { formatMessage } = useSafeIntl();
    const { item, state, canAct } = step;
    const isDone = DONE_STATES.includes(state);
    return (
        <Box sx={{ flex: 1, minWidth: 0, pb: 2 }}>
            <Typography
                sx={{
                    fontSize: 14,
                    color:
                        state === 'notStarted'
                            ? 'text.secondary'
                            : 'text.primary',
                    fontWeight: state === 'pending' ? 600 : 400,
                }}
            >
                {formatMessage(MESSAGES.stepNumberName, {
                    order: `${item.order}`,
                    name: item.name,
                })}
            </Typography>
            <StepStatus step={step} />
            {isDone ? (
                <>
                    <StepActor item={item} />
                    <StepComment step={step} />
                </>
            ) : (
                <StepRoles step={step} />
            )}
            {state === 'pending' && canAct && (
                <PendingStepActions
                    instanceId={instanceId}
                    nodeId={item.id}
                    stepOrder={item.order}
                />
            )}
            {item.type === 'NEXT_BYPASS' && canAct && (
                <BypassStepActions
                    instanceId={instanceId}
                    nodeSlug={item.node_template_slug}
                    stepOrder={item.order}
                />
            )}
        </Box>
    );
};

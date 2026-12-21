import React, { FunctionComponent, ReactNode } from 'react';
import CancelIcon from '@mui/icons-material/Cancel';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import PersonIcon from '@mui/icons-material/Person';
import RedoIcon from '@mui/icons-material/Redo';
import ScheduleIcon from '@mui/icons-material/Schedule';
import Typography from '@mui/material/Typography/Typography';
import { IntlMessage, useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../../messages';
import { StepState, ValidationStep } from './validationStepsUtils';

const statusStyle = {
    display: 'flex',
    alignItems: 'center',
    gap: 0.5,
    fontSize: 13,
    mt: 0.25,
    '& svg': { fontSize: 16 },
};

const statuses: Record<
    Exclude<StepState, 'pending'>,
    { icon: ReactNode; message: IntlMessage; color: string }
> = {
    approved: {
        icon: <CheckCircleIcon />,
        message: MESSAGES.approved,
        color: 'success.dark',
    },
    rejected: {
        icon: <CancelIcon />,
        message: MESSAGES.rejected,
        color: 'error.main',
    },
    skipped: {
        icon: <RedoIcon />,
        message: MESSAGES.skipped,
        color: 'text.secondary',
    },
    notStarted: {
        icon: <ScheduleIcon />,
        message: MESSAGES.notStarted,
        color: 'text.secondary',
    },
};

const getStatus = (step: ValidationStep) =>
    step.state === 'pending'
        ? {
              icon: <PersonIcon />,
              message: step.canAct
                  ? MESSAGES.pendingWaitingOnYou
                  : MESSAGES.pending,
              color: 'text.primary',
          }
        : statuses[step.state];

/** State of a step, e.g. "Approved", or "Pending — waiting on you" */
export const StepStatus: FunctionComponent<{ step: ValidationStep }> = ({
    step,
}) => {
    const { formatMessage } = useSafeIntl();
    const { icon, message, color } = getStatus(step);
    return (
        <Typography component="div" sx={{ ...statusStyle, color }}>
            {icon}
            {formatMessage(message)}
        </Typography>
    );
};

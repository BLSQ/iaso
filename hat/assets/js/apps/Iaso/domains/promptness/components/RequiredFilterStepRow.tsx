import React, { FunctionComponent } from 'react';
import Check from '@mui/icons-material/Check';
import Box from '@mui/material/Box/Box';
import { SxProps, Theme } from '@mui/material/styles';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../messages';

export type RequiredFilterStepStatus =
    | 'done'
    | 'required'
    | 'waiting'
    | 'error';

export type RequiredFilterStep = {
    key: string;
    label: string;
    description: string;
    // Displayed in red below the description
    error?: string;
    status: RequiredFilterStepStatus;
};

type Props = {
    step: RequiredFilterStep;
    number: number;
};

// Done and error steps are conveyed by the badge (check or red) and the description
const STATUS_MESSAGES: Partial<
    Record<RequiredFilterStepStatus, (typeof MESSAGES)[keyof typeof MESSAGES]>
> = {
    required: MESSAGES.stepRequired,
    waiting: MESSAGES.stepWaiting,
};

const styles: SxStyles = {
    root: {
        display: 'flex',
        alignItems: 'center',
        gap: 2,
        px: 2,
        py: 1.5,
        textAlign: 'left',
        border: theme => `1px solid ${theme.palette.divider}`,
        borderRadius: 1,
    },
    waiting: {
        backgroundColor: 'action.hover',
        color: 'text.disabled',
    },
    number: {
        width: 28,
        height: 28,
        borderRadius: '50%',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
        fontSize: 14,
        fontWeight: 'bold',
        color: 'common.white',
        backgroundColor: 'primary.main',
    },
    text: {
        flex: 1,
        minWidth: 0,
    },
    description: {
        color: 'text.secondary',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
    },
    error: {
        color: 'error.main',
    },
    required: {
        color: 'error.main',
        ml: 0.5,
    },
};

const getNumberColor = (status: RequiredFilterStepStatus): string => {
    switch (status) {
        case 'done':
            return 'success.main';
        case 'error':
            return 'error.main';
        case 'waiting':
            return 'action.disabled';
        default:
            return 'primary.main';
    }
};

// One required filter of the empty state, with its progress
export const RequiredFilterStepRow: FunctionComponent<Props> = ({
    step,
    number,
}) => {
    const { formatMessage } = useSafeIntl();
    const isWaiting = step.status === 'waiting';
    const statusMessage = STATUS_MESSAGES[step.status];
    return (
        <Box sx={[styles.root, isWaiting && styles.waiting] as SxProps<Theme>}>
            <Box
                sx={
                    [
                        styles.number,
                        { backgroundColor: getNumberColor(step.status) },
                    ] as SxProps<Theme>
                }
            >
                {step.status === 'done' ? <Check fontSize="small" /> : number}
            </Box>
            <Box sx={styles.text}>
                <Typography
                    variant="body2"
                    fontWeight="medium"
                    color={isWaiting ? 'text.disabled' : 'text.primary'}
                >
                    {step.label}
                    <Box component="span" sx={styles.required}>
                        *
                    </Box>
                </Typography>
                <Typography variant="body2" noWrap sx={styles.description}>
                    {step.description}
                </Typography>
                {step.error && (
                    <Typography variant="body2" sx={styles.error}>
                        {step.error}
                    </Typography>
                )}
            </Box>
            {statusMessage && (
                <Typography
                    variant="body2"
                    color={isWaiting ? 'text.disabled' : 'text.secondary'}
                >
                    {formatMessage(statusMessage)}
                </Typography>
            )}
        </Box>
    );
};

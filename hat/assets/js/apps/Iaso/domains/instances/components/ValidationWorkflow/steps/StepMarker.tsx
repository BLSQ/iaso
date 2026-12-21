import React, { FunctionComponent, ReactNode } from 'react';
import CheckIcon from '@mui/icons-material/Check';
import CloseIcon from '@mui/icons-material/Close';
import HourglassBottomIcon from '@mui/icons-material/HourglassBottom';
import RedoIcon from '@mui/icons-material/Redo';
import Box from '@mui/material/Box/Box';
import { StepState, ValidationStep } from './validationStepsUtils';

export const MARKER_SIZE = 24;

const markerStyle = {
    width: MARKER_SIZE,
    height: MARKER_SIZE,
    borderRadius: '50%',
    display: 'grid',
    placeItems: 'center',
    fontSize: 12,
    '& svg': { fontSize: 16 },
};

const stateStyles: Record<StepState, object> = {
    approved: { bgcolor: 'success.main', color: 'common.white' },
    rejected: { bgcolor: 'error.main', color: 'common.white' },
    pending: { bgcolor: 'primary.main', color: 'common.white' },
    skipped: { bgcolor: 'grey.300', color: 'text.secondary' },
    notStarted: {
        border: 1,
        borderColor: 'grey.400',
        color: 'text.disabled',
    },
};

const icons: Partial<Record<StepState, ReactNode>> = {
    approved: <CheckIcon />,
    rejected: <CloseIcon />,
    pending: <HourglassBottomIcon />,
    skipped: <RedoIcon />,
};

/** Round marker of a step: its state icon, or its number when not started */
export const StepMarker: FunctionComponent<{ step: ValidationStep }> = ({
    step,
}) => (
    <Box sx={{ ...markerStyle, ...stateStyles[step.state] }} aria-hidden>
        {icons[step.state] ?? step.item.order}
    </Box>
);

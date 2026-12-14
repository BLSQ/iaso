import React, { FunctionComponent } from 'react';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../../../messages';
import { ValidationStep } from './validationSteps';

const commentBox = {
    mt: 1,
    pl: 1.25,
    borderLeft: 3,
};

const styles: SxStyles = {
    root: { ...commentBox, borderColor: 'divider' },
    rootRejected: { ...commentBox, borderColor: 'error.main' },
    label: { fontSize: 12, color: 'text.secondary' },
    comment: { fontSize: 13, whiteSpace: 'pre-wrap', wordBreak: 'break-word' },
};

/**
 * The comment left when completing a step: the reason of a rejection, which
 * the submitter and every validator can see, or the comment of an approval.
 */
export const StepComment: FunctionComponent<{ step: ValidationStep }> = ({
    step,
}) => {
    const { formatMessage } = useSafeIntl();
    const comment = step.item.comment?.trim();
    if (!comment) {
        return null;
    }
    const isRejected = step.state === 'rejected';
    return (
        <Box sx={isRejected ? styles.rootRejected : styles.root}>
            <Typography sx={styles.label}>
                {formatMessage(
                    isRejected ? MESSAGES.reasonForRejection : MESSAGES.comment,
                )}
            </Typography>
            <Typography sx={styles.comment}>{comment}</Typography>
        </Box>
    );
};

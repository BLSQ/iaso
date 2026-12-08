import React from 'react';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import Accordion from '@mui/material/Accordion/Accordion';
import AccordionDetails from '@mui/material/AccordionDetails/AccordionDetails';
import AccordionSummary from '@mui/material/AccordionSummary/AccordionSummary';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import moment from 'moment';
import { SubmissionList } from 'Iaso/domains/instances/components/ValidationWorkflow/timeline/SubmissionList';
import { ValidationNodeRetrieveResponseSubmission } from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../../../messages';

type SubmissionAccordionProps = {
    order: number;
    isMostRecent: boolean;
    submission: ValidationNodeRetrieveResponseSubmission;
    totalSteps: number;
    createdAt: string;
    createdBy: string;
    instanceId: number;
    isFirstSubmission: boolean;
};

const statusColors: Record<
    ValidationNodeRetrieveResponseSubmission['general_validation_status'],
    string
> = {
    PENDING: 'warning.dark',
    REJECTED: 'error.main',
    APPROVED: 'success.dark',
};

const styles: SxStyles = {
    accordion: {
        '&:not(:last-child)': { mb: 1 },
        '&::before': { display: 'none' },
    },
    summary: {
        minHeight: 40,
        px: 1.5,
        '&.Mui-expanded': { minHeight: 40 },
        '& .MuiAccordionSummary-content, & .MuiAccordionSummary-content.Mui-expanded':
            {
                my: 1,
                alignItems: 'center',
                gap: 1,
                minWidth: 0,
            },
    },
    line: {
        flex: 1,
        minWidth: 0,
        fontSize: 13,
        color: 'text.secondary',
        whiteSpace: 'nowrap',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
    },
    order: { color: 'text.primary', fontWeight: 500 },
    status: { fontSize: 13, fontWeight: 500, flexShrink: 0 },
};

/**
 * One earlier version of the submission, on a single line
 * ("Submission 1 · Aline Kabeya · 12/11 · Rejected"); its steps and their
 * comments show once expanded.
 */
export const SubmissionAccordion = ({
    totalSteps,
    submission,
    order,
    isMostRecent,
    createdAt,
    createdBy,
    instanceId,
    isFirstSubmission,
}: SubmissionAccordionProps) => {
    const { formatMessage } = useSafeIntl();
    const status = submission.general_validation_status;
    const createdOn = moment(createdAt);

    return (
        <Accordion
            defaultExpanded={isMostRecent}
            disableGutters
            elevation={0}
            variant="outlined"
            sx={styles.accordion}
        >
            <AccordionSummary
                expandIcon={<ExpandMoreIcon fontSize="small" />}
                sx={styles.summary}
            >
                <Typography component="span" sx={styles.line}>
                    <Box component="span" sx={styles.order}>
                        {formatMessage(MESSAGES.submissionOrder, {
                            number: `${order}`,
                        })}
                    </Box>
                    {' · '}
                    {createdBy}
                    {' · '}
                    <Box
                        component="span"
                        title={createdOn.format('YYYY-MM-DD HH:mm:ss')}
                    >
                        {createdOn.format('DD/MM')}
                    </Box>
                </Typography>
                <Typography
                    component="span"
                    sx={{ ...styles.status, color: statusColors[status] }}
                >
                    {formatMessage(
                        MESSAGES[
                            status.toLowerCase() as
                                | 'rejected'
                                | 'approved'
                                | 'pending'
                        ],
                    )}
                </Typography>
            </AccordionSummary>
            <AccordionDetails>
                <SubmissionList
                    isFirstSubmission={isFirstSubmission}
                    timeline={submission.timeline}
                    totalSteps={totalSteps}
                    instanceId={instanceId}
                />
            </AccordionDetails>
        </Accordion>
    );
};

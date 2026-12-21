import React, { useMemo } from 'react';
import Alert from '@mui/material/Alert/Alert';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import MESSAGES from 'Iaso/domains/instances/messages';
import { ValidationNodeRetrieveResponse } from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';
import { SxStyles } from 'Iaso/types/general';
import { ValidationSteps } from './steps/ValidationSteps';
import { getValidationSteps } from './steps/validationStepsUtils';
import { SubmissionAccordion } from './timeline/SubmissionAccordion';

const styles: SxStyles = {
    caption: { fontSize: 12, color: 'text.secondary' },
};

type Props = {
    instanceId: number;
    data?: ValidationNodeRetrieveResponse;
    workflowName?: string;
};

export const InstanceValidation = ({
    instanceId,
    data,
    workflowName,
}: Props) => {
    const { formatMessage } = useSafeIntl();
    const steps = useMemo(() => getValidationSteps(data), [data]);

    if (!data?.validation_status) {
        return (
            <Alert severity={'info'}>{formatMessage(MESSAGES.noData)}</Alert>
        );
    }
    // newest first: the first one is the current version, the others are history
    const [, ...earlierSubmissions] = data.submissions ?? [];
    return (
        <Box sx={{ width: '100%' }}>
            <Typography sx={{ ...styles.caption, mb: 1.5 }}>
                {formatMessage(MESSAGES.validationModule, {
                    workflow: workflowName ?? data.workflow,
                })}
            </Typography>
            <ValidationSteps instanceId={instanceId} steps={steps} />
            {earlierSubmissions.length > 0 && (
                <Box sx={{ mt: 1 }}>
                    <Typography sx={{ ...styles.caption, mb: 1 }}>
                        {formatMessage(MESSAGES.earlierVersions)}
                    </Typography>
                    {earlierSubmissions.map((submission, idx) => (
                        <SubmissionAccordion
                            key={`submission-${submission.created_at}`}
                            instanceId={instanceId}
                            totalSteps={data.total_steps}
                            isMostRecent={false}
                            submission={submission}
                            order={earlierSubmissions.length - idx}
                            createdAt={submission.created_at}
                            createdBy={submission.created_by}
                            isFirstSubmission={
                                idx === earlierSubmissions.length - 1
                            }
                        />
                    ))}
                </Box>
            )}
        </Box>
    );
};

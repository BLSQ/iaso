import React, { FunctionComponent } from 'react';
import Divider from '@mui/material/Divider/Divider';
import Paper from '@mui/material/Paper/Paper';
import { getDisplayName, useCurrentUser } from 'Iaso/utils/usersUtils';
import { Instance } from '../../types/instance';
import { useSubmissionValidation } from '../ValidationWorkflow/useSubmissionValidation';
import { DecisionBand } from './DecisionBand';
import { getPendingDecision } from './pendingDecision';
import { SubmissionSummary } from './SubmissionSummary';
import { TechnicalDetails } from './TechnicalDetails';
import { useTechnicalRows } from './useTechnicalRows';

type Props = {
    currentInstance: Instance;
    showHistoryLink: boolean;
};

/**
 * Header card of the submission page: the decision waiting on the user (if
 * any), the key facts of the submission, and its technical details folded away.
 */
export const SubmissionHeader: FunctionComponent<Props> = ({
    currentInstance,
    showHistoryLink,
}) => {
    const { data: validationData } = useSubmissionValidation(
        currentInstance.id,
    );
    const currentUser = useCurrentUser();
    const decision = currentInstance.deleted
        ? undefined
        : getPendingDecision(validationData, currentUser.user_id);
    const createdBy = currentInstance.created_by
        ? getDisplayName(currentInstance.created_by)
        : undefined;
    const technicalRows = useTechnicalRows(
        currentInstance,
        createdBy,
        showHistoryLink,
    );

    return (
        <Paper elevation={0} variant="outlined" sx={{ p: 2, mb: 3 }}>
            {decision && (
                <>
                    <DecisionBand
                        instanceId={currentInstance.id}
                        decision={decision}
                    />
                    <Divider sx={{ mt: 2 }} />
                </>
            )}
            <SubmissionSummary
                currentInstance={currentInstance}
                createdBy={createdBy}
            />
            <Divider />
            <TechnicalDetails
                rows={technicalRows}
                xmlFileUrl={currentInstance.file_url}
            />
        </Paper>
    );
};

import React, { FunctionComponent, ReactNode } from 'react';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { textPlaceholder, useSafeIntl } from 'bluesquare-components';
import { LinkToForm } from 'Iaso/domains/forms/components/LinkToForm';
import { LinkToOrgUnit } from 'Iaso/domains/orgUnits/components/LinkToOrgUnit';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../../messages';
import { Instance } from '../../types/instance';
import { formatTimestamp } from '../../utils/formatDate';

const styles: SxStyles = {
    root: {
        display: 'flex',
        flexWrap: 'wrap',
        columnGap: 4,
        rowGap: 1.5,
        py: 1.5,
    },
    label: { fontSize: 12, color: 'text.secondary' },
    value: {
        fontSize: 13,
        display: 'flex',
        alignItems: 'center',
        gap: 0.5,
    },
};

const SummaryItem: FunctionComponent<{
    label: string;
    children: ReactNode;
}> = ({ label, children }) => (
    <Box>
        <Typography sx={styles.label}>{label}</Typography>
        <Typography component="div" sx={styles.value}>
            {children}
        </Typography>
    </Box>
);

type Props = {
    currentInstance: Instance;
    createdBy?: string;
};

/** Key facts of the submission: form, submitter, date and org unit */
export const SubmissionSummary: FunctionComponent<Props> = ({
    currentInstance,
    createdBy,
}) => {
    const { formatMessage } = useSafeIntl();
    return (
        <Box sx={styles.root}>
            <SummaryItem label={formatMessage(MESSAGES.form)}>
                <LinkToForm
                    formId={currentInstance.form_id}
                    formName={currentInstance.form_name}
                />
            </SummaryItem>
            <SummaryItem label={formatMessage(MESSAGES.submittedBy)}>
                {createdBy || textPlaceholder}
            </SummaryItem>
            <SummaryItem label={formatMessage(MESSAGES.submittedOn)}>
                {formatTimestamp(currentInstance.created_at) || textPlaceholder}
            </SummaryItem>
            <SummaryItem label={formatMessage(MESSAGES.org_unit)}>
                {currentInstance.org_unit ? (
                    <LinkToOrgUnit orgUnit={currentInstance.org_unit} />
                ) : (
                    textPlaceholder
                )}
            </SummaryItem>
        </Box>
    );
};

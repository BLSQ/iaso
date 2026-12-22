import React, { FunctionComponent } from 'react';
import Download from '@mui/icons-material/Download';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Stack from '@mui/material/Stack/Stack';
import {
    useSafeIntl,
    AddButton as AddButtonComponent,
} from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import { djangoStaticUrl } from 'Iaso/utils/djangoStaticUrl';
import { baseUrls } from '../../../constants/urls';
import { PERIOD_TYPE_DAY } from '../../periods/constants';
import MESSAGES from '../messages';
import { FormSectionCard } from './FormSectionCard';
import FormVersionsDialog from './FormVersionsDialogComponent';
import { FormVersionsFilters } from './FormVersionsFilters';
import { FormVersionsTable } from './FormVersionsTable';

const baseUrl = baseUrls.formDetail;

const styles = {
    actions: {
        '& .MuiButton-root': { whiteSpace: 'nowrap' },
    },
    filters: {
        px: 2.5,
        pt: 2,
        minWidth: 0,
    },
} satisfies SxStyles;

type Props = {
    params: Record<string, any>;
    periodType?: string;
    formId?: number;
};

const FormVersionsComponent: FunctionComponent<Props> = ({
    periodType = PERIOD_TYPE_DAY,
    formId,
    params,
}) => {
    const { formatMessage } = useSafeIntl();
    if (!formId) return null;
    const templateUrl = djangoStaticUrl('templates/XLSForm_Template.xlsx');
    return (
        <FormSectionCard
            title={formatMessage(MESSAGES.formVersions)}
            disableContentPadding
            action={
                <Stack direction="row" gap={1} sx={styles.actions}>
                    <Button
                        variant="outlined"
                        size="small"
                        startIcon={<Download />}
                        href={templateUrl}
                        target="_blank"
                        download
                    >
                        {formatMessage(MESSAGES.downloadTemplate)}
                    </Button>
                    <FormVersionsDialog
                        formId={formId}
                        periodType={periodType}
                        titleMessage={MESSAGES.createFormVersion}
                        renderTrigger={({ openDialog }) => (
                            <AddButtonComponent
                                onClick={openDialog}
                                message={MESSAGES.createFormVersion}
                                dataTestId="open-dialog-button"
                                size="small"
                            />
                        )}
                    />
                </Stack>
            }
        >
            <Box sx={styles.filters}>
                <FormVersionsFilters baseUrl={baseUrl} params={params} />
            </Box>
            <FormVersionsTable
                baseUrl={baseUrl}
                params={params}
                formId={formId}
                periodType={periodType}
            />
        </FormSectionCard>
    );
};

export default FormVersionsComponent;

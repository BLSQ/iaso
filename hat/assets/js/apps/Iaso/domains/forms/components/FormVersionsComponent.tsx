import React, { FunctionComponent } from 'react';
import FileDownload from '@mui/icons-material/FileDownload';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import {
    useSafeIntl,
    AddButton as AddButtonComponent,
} from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import { djangoStaticUrl } from 'Iaso/utils/djangoStaticUrl';
import { baseUrls } from '../../../constants/urls';
import { PERIOD_TYPE_DAY } from '../../periods/constants';
import MESSAGES from '../messages';
import FormVersionsDialog from './FormVersionsDialogComponent';
import { FormVersionsFilters } from './FormVersionsFilters';
import { FormVersionsTable } from './FormVersionsTable';

const baseUrl = baseUrls.formDetail;

const styles = {
    toolbar: {
        mb: 2,
        display: 'flex',
        flexDirection: { xs: 'column', sm: 'row' },
        alignItems: { xs: 'stretch', sm: 'center' },
        gap: 2,
    },
    filters: {
        flexGrow: 1,
        minWidth: 0,
    },
    actions: {
        alignSelf: { xs: 'flex-end', sm: 'auto' },
        display: 'flex',
        flexWrap: { xs: 'wrap', sm: 'nowrap' },
        justifyContent: 'flex-end',
        gap: 2,
        flexShrink: 0,
        '& .MuiButton-root': { whiteSpace: 'nowrap' },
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
        <Box>
            <Box sx={styles.toolbar}>
                <Box sx={styles.filters}>
                    <FormVersionsFilters baseUrl={baseUrl} params={params} />
                </Box>
                <Box sx={styles.actions}>
                    <Button
                        variant="outlined"
                        size="small"
                        startIcon={<FileDownload />}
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
                </Box>
            </Box>
            <FormVersionsTable
                baseUrl={baseUrl}
                params={params}
                formId={formId}
                periodType={periodType}
            />
        </Box>
    );
};

export default FormVersionsComponent;

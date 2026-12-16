import React, { FunctionComponent } from 'react';
import AutoAwesome from '@mui/icons-material/AutoAwesome';
import FiberManualRecord from '@mui/icons-material/FiberManualRecord';
import History from '@mui/icons-material/History';
import Save from '@mui/icons-material/Save';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Chip from '@mui/material/Chip/Chip';
import Divider from '@mui/material/Divider/Divider';
import { alpha } from '@mui/material/styles';
import Typography from '@mui/material/Typography/Typography';
import { makeRedirectionUrl, useSafeIntl } from 'bluesquare-components';
import { DisplayIfUserHasPerm } from '../../../components/DisplayIfUserHasPerm';
import { LinkWithLocationForwardRef } from '../../../components/nav/LinkWithLocationForwardRef';
import GLOBAL_MESSAGES from '../../../constants/messages';
import { baseUrls } from '../../../constants/urls';
import { SxStyles } from '../../../types/general';
import {
    FORMS,
    SUBMISSIONS,
    SUBMISSIONS_UPDATE,
} from '../../../utils/permissions';
import { useCurrentUser } from '../../../utils/usersUtils';
import { userHasAccessToModule } from '../../users/utils';
import MESSAGES from '../messages';

const styles: SxStyles = {
    mainRow: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 2,
    },
    titleBox: {
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: 1.5,
        minWidth: 0,
    },
    unsavedChip: {
        color: 'warning.dark',
        borderColor: theme => alpha(theme.palette.warning.main, 0.4),
        backgroundColor: theme => alpha(theme.palette.warning.main, 0.08),
        '& .MuiChip-icon': {
            color: 'warning.main',
            fontSize: 8,
            ml: 1,
        },
    },
    actions: {
        display: 'flex',
        alignItems: 'center',
        gap: 1,
        flexShrink: 0,
    },
    button: { textTransform: 'none' },
    links: {
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: 1.5,
        mt: 1,
    },
    link: {
        color: 'text.primary',
        minWidth: 0,
        px: 0.5,
    },
};

type Props = {
    title: string;
    formId?: number | string;
    isModified: boolean;
    showCancel: boolean;
    cancelDisabled: boolean;
    saveDisabled: boolean;
    onCancel: () => void;
    onSave: () => void;
    maxWidth?: number | string;
};

export const FormDetailHeader: FunctionComponent<Props> = ({
    title,
    formId,
    isModified,
    showCancel,
    cancelDisabled,
    saveDisabled,
    onCancel,
    onSave,
    maxWidth = 'none',
}) => {
    const { formatMessage } = useSafeIntl();
    const currentUser = useCurrentUser();
    const hasFormAIModule = userHasAccessToModule('FORM_AI', currentUser);
    const logsUrl = `/${baseUrls.apiLogs}/?objectId=${formId}&contentType=iaso.form`;
    const hasLinks = Boolean(formId);

    return (
        <Box
            sx={{
                position: 'sticky',
                top: 0,
                zIndex: theme => theme.zIndex.appBar - 1,
                backgroundColor: theme => theme.palette.grey[100],
            }}
            data-testid="form-detail-header"
        >
            <Box maxWidth={maxWidth} mx="auto" py={2}>
                <Box sx={styles.mainRow}>
                    <Box sx={styles.titleBox}>
                        <Typography
                            variant="h6"
                            component="h1"
                            fontSize="1.1rem"
                            lineHeight={1.4}
                        >
                            {title}
                        </Typography>
                        {isModified && (
                            <Chip
                                size="small"
                                variant="outlined"
                                icon={<FiberManualRecord />}
                                label={formatMessage(MESSAGES.unsavedChanges)}
                                data-testid="form-detail-unsaved"
                                sx={styles.unsavedChip}
                            />
                        )}
                    </Box>
                    <Box sx={styles.actions}>
                        {showCancel && (
                            <Button
                                data-id="form-detail-cancel"
                                variant="outlined"
                                disabled={cancelDisabled}
                                onClick={onCancel}
                                sx={styles.button}
                            >
                                {formatMessage(MESSAGES.cancel)}
                            </Button>
                        )}
                        <Button
                            data-id="form-detail-confirm"
                            variant="contained"
                            color="primary"
                            startIcon={<Save />}
                            disabled={saveDisabled}
                            onClick={onSave}
                            sx={styles.button}
                        >
                            {formatMessage(MESSAGES.save)}
                        </Button>
                    </Box>
                </Box>
                {hasLinks && (
                    <>
                        <Divider sx={{ mt: 1.5 }} />
                        <Box sx={styles.links}>
                            {hasFormAIModule && (
                                <DisplayIfUserHasPerm permissions={[FORMS]}>
                                    <Button
                                        size="small"
                                        startIcon={<AutoAwesome />}
                                        component={LinkWithLocationForwardRef}
                                        to={makeRedirectionUrl(
                                            baseUrls.formAI,
                                            { formId },
                                        )}
                                        sx={styles.link}
                                    >
                                        {formatMessage(GLOBAL_MESSAGES.formAI)}
                                    </Button>
                                </DisplayIfUserHasPerm>
                            )}
                            <DisplayIfUserHasPerm
                                permissions={[SUBMISSIONS, SUBMISSIONS_UPDATE]}
                            >
                                <Button
                                    size="small"
                                    startIcon={<TableChartOutlined />}
                                    component={LinkWithLocationForwardRef}
                                    to={`/${baseUrls.instances}/formIds/${formId}/tab/list/isSearchActive/true`}
                                    sx={styles.link}
                                >
                                    {formatMessage(MESSAGES.submissions)}
                                </Button>
                            </DisplayIfUserHasPerm>
                            <Button
                                size="small"
                                startIcon={<History />}
                                href={logsUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                sx={styles.link}
                            >
                                {formatMessage(MESSAGES.history)}
                            </Button>
                        </Box>
                    </>
                )}
            </Box>
        </Box>
    );
};

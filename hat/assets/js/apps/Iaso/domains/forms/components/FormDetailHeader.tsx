import React, { FunctionComponent } from 'react';
import AutoAwesome from '@mui/icons-material/AutoAwesome';
import History from '@mui/icons-material/History';
import QueryStats from '@mui/icons-material/QueryStats';
import Save from '@mui/icons-material/Save';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Divider from '@mui/material/Divider/Divider';
import Typography from '@mui/material/Typography/Typography';
import { makeRedirectionUrl, useSafeIntl } from 'bluesquare-components';
import { DisplayIfUserHasPerm } from '../../../components/DisplayIfUserHasPerm';
import { LinkWithLocationForwardRef } from '../../../components/nav/LinkWithLocationForwardRef';
import GLOBAL_MESSAGES from '../../../constants/messages';
import { baseUrls } from '../../../constants/urls';
import {
    COMPLETENESS_STATS,
    FORMS,
    SUBMISSIONS,
    SUBMISSIONS_UPDATE,
} from '../../../utils/permissions';
import { useCurrentUser } from '../../../utils/usersUtils';
import { getCurrentPeriodString } from '../../periods/utils';
import { userHasAccessToModule } from '../../users/utils';
import { useGetPromptnessDefaultParentId } from '../hooks/useGetPromptnessDefaultParentId';
import MESSAGES from '../messages';

type Props = {
    title: string;
    formId?: number | string;
    periodType?: string | null;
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
    periodType,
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
    // Promptness is only computed for forms which have a period type
    const defaultPromptnessParentId = useGetPromptnessDefaultParentId(
        Boolean(formId && periodType),
    );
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
            <Box
                maxWidth={maxWidth}
                mx="auto"
                py={2}
                display="flex"
                alignItems="center"
                justifyContent="space-between"
                flexWrap="wrap"
                gap={1}
            >
                <Box>
                    <Typography variant="h6" component="h1">
                        {title}
                    </Typography>
                    <Typography
                        variant="caption"
                        component="div"
                        color="warning.main"
                        data-testid="form-detail-unsaved"
                        aria-hidden={!isModified}
                        sx={{ visibility: isModified ? 'visible' : 'hidden' }}
                    >
                        {formatMessage(MESSAGES.unsavedChanges)}
                    </Typography>
                </Box>
                <Box display="flex" alignItems="center" gap={1}>
                    {hasLinks && (
                        <>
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
                                >
                                    {formatMessage(MESSAGES.submissions)}
                                </Button>
                            </DisplayIfUserHasPerm>
                            {periodType && (
                                <DisplayIfUserHasPerm
                                    permissions={[COMPLETENESS_STATS]}
                                >
                                    <Button
                                        size="small"
                                        startIcon={<QueryStats />}
                                        component={LinkWithLocationForwardRef}
                                        to={makeRedirectionUrl(
                                            baseUrls.promptness,
                                            {
                                                formId,
                                                period: getCurrentPeriodString(
                                                    periodType,
                                                ),
                                                parentId:
                                                    defaultPromptnessParentId,
                                            },
                                        )}
                                    >
                                        {formatMessage(MESSAGES.promptness)}
                                    </Button>
                                </DisplayIfUserHasPerm>
                            )}
                            <Button
                                size="small"
                                startIcon={<History />}
                                href={logsUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                            >
                                {formatMessage(MESSAGES.history)}
                            </Button>
                        </>
                    )}
                    {hasLinks && (
                        <Divider
                            orientation="vertical"
                            flexItem
                            sx={{ mx: 1 }}
                        />
                    )}
                    {showCancel && (
                        <Button
                            data-id="form-detail-cancel"
                            variant="outlined"
                            disabled={cancelDisabled}
                            onClick={onCancel}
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
                    >
                        {formatMessage(MESSAGES.save)}
                    </Button>
                </Box>
            </Box>
        </Box>
    );
};

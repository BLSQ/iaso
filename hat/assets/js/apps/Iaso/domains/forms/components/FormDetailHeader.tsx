import React, { FC } from 'react';
import AutoAwesome from '@mui/icons-material/AutoAwesome';
import FiberManualRecord from '@mui/icons-material/FiberManualRecord';
import History from '@mui/icons-material/History';
import Save from '@mui/icons-material/Save';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import Button from '@mui/material/Button/Button';
import Chip from '@mui/material/Chip/Chip';
import Stack from '@mui/material/Stack/Stack';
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

const styles = {
    name: {
        minWidth: 0,
    },
    unsavedChip: {
        flexShrink: 0,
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
        whiteSpace: 'nowrap',
    },
    link: {
        color: 'text.primary',
    },
} satisfies SxStyles;

type TitleProps = {
    name?: string;
    isModified: boolean;
};

export const FormDetailHeaderTitle: FC<TitleProps> = ({ name, isModified }) => {
    const { formatMessage } = useSafeIntl();
    return (
        <>
            <Typography
                variant="inherit"
                component="h1"
                noWrap
                title={name}
                sx={styles.name}
            >
                {name?.trim() || formatMessage(MESSAGES.newForm)}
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
        </>
    );
};

const FormLinks: FC<{ formId: number }> = ({ formId }) => {
    const { formatMessage } = useSafeIntl();
    const currentUser = useCurrentUser();
    const hasFormAIModule = userHasAccessToModule('FORM_AI', currentUser);
    return (
        <>
            {hasFormAIModule && (
                <DisplayIfUserHasPerm permissions={[FORMS]}>
                    <Button
                        size="small"
                        startIcon={<AutoAwesome />}
                        component={LinkWithLocationForwardRef}
                        to={makeRedirectionUrl(baseUrls.formAI, { formId })}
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
                href={`/${baseUrls.apiLogs}/?objectId=${formId}&contentType=iaso.form`}
                target="_blank"
                rel="noopener noreferrer"
                sx={styles.link}
            >
                {formatMessage(MESSAGES.history)}
            </Button>
        </>
    );
};

type ActionsProps = {
    formId?: number;
    cancelDisabled: boolean;
    saveDisabled: boolean;
    onCancel: () => void;
    onSave: () => void;
};

export const FormDetailHeaderActions: FC<ActionsProps> = ({
    formId,
    cancelDisabled,
    saveDisabled,
    onCancel,
    onSave,
}) => {
    const { formatMessage } = useSafeIntl();
    return (
        <Stack direction="row" alignItems="center" gap={1} sx={styles.actions}>
            {formId && <FormLinks formId={formId} />}
            <Button
                data-id="form-detail-cancel"
                variant="outlined"
                size="small"
                disabled={cancelDisabled}
                onClick={onCancel}
            >
                {formatMessage(MESSAGES.cancel)}
            </Button>
            <Button
                data-id="form-detail-confirm"
                variant="contained"
                size="small"
                startIcon={<Save />}
                disabled={saveDisabled}
                onClick={onSave}
            >
                {formatMessage(MESSAGES.save)}
            </Button>
        </Stack>
    );
};

import React, { ReactNode } from 'react';
import Box from '@mui/material/Box/Box';
import {
    IntlMessage,
    LinkWithLocation,
    useSafeIntl,
} from 'bluesquare-components';
import { baseUrls } from 'Iaso/constants/urls';
import {
    INSTANCE_METAS_FIELDS,
    INSTANCE_STATUS_ERROR,
    INSTANCE_STATUS_EXPORTED,
    INSTANCE_STATUS_READY,
} from '../../constants';
import MESSAGES from '../../messages';
import { Instance } from '../../types/instance';
import { formatTimestamp } from '../../utils/formatDate';

export type TechnicalRow = [label: string, value: ReactNode];

const STATUS_LABELS: Record<string, IntlMessage> = {
    [INSTANCE_STATUS_READY]: MESSAGES.ready,
    [INSTANCE_STATUS_ERROR]: MESSAGES.error,
    [INSTANCE_STATUS_EXPORTED]: MESSAGES.exported,
};

/** Render a value through its INSTANCE_METAS_FIELDS renderer (planning link, period) */
const metaFieldValue = (key: string, instance: Instance): ReactNode => {
    const field = INSTANCE_METAS_FIELDS.find(f => f.key === key);
    return field?.renderValue?.(instance);
};

/** Technical details of the submission, as label / value rows */
export const useTechnicalRows = (
    currentInstance: Instance,
    createdBy: string | undefined,
    showHistoryLink: boolean,
): TechnicalRow[] => {
    const { formatMessage } = useSafeIntl();
    const statusLabel = STATUS_LABELS[currentInstance.status];
    const lastUpdated = [
        currentInstance.last_modified_by,
        formatTimestamp(currentInstance.updated_at),
    ]
        .filter(Boolean)
        .join(' · ');

    return [
        [
            formatMessage(MESSAGES.submissionStatus),
            statusLabel ? formatMessage(statusLabel) : currentInstance.status,
        ],
        [
            formatMessage(MESSAGES.period),
            metaFieldValue('period', currentInstance),
        ],
        [formatMessage(MESSAGES.created_by), createdBy],
        [
            formatMessage(MESSAGES.created_at),
            formatTimestamp(currentInstance.created_at),
        ],
        [
            formatMessage(MESSAGES.source_created_at),
            formatTimestamp(currentInstance.source_created_at),
        ],
        [
            formatMessage(
                currentInstance.deleted
                    ? MESSAGES.deleted_at
                    : MESSAGES.lastUpdated,
            ),
            <>
                {lastUpdated}
                {showHistoryLink && (
                    <Box component="span" sx={{ ml: 1.5 }}>
                        <LinkWithLocation
                            to={`/${baseUrls.compareInstanceLogs}/instanceIds/${currentInstance.id}`}
                        >
                            {formatMessage(MESSAGES.seeAllVersions)}
                        </LinkWithLocation>
                    </Box>
                )}
            </>,
        ],
        [formatMessage(MESSAGES.project_name), currentInstance.project?.name],
        [
            formatMessage(MESSAGES.planning),
            metaFieldValue('planning', currentInstance),
        ],
        [
            formatMessage(MESSAGES.formVersion),
            currentInstance.file_content?._version,
        ],
        [formatMessage(MESSAGES.device_id), currentInstance.device_id],
        [
            formatMessage(MESSAGES.device_app_version),
            currentInstance.device_app_version,
        ],
        [formatMessage(MESSAGES.uuid), currentInstance.uuid],
    ];
};

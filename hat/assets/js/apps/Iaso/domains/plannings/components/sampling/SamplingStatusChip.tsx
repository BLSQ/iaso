import React, { FC } from 'react';
import { ColorChip, useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../messages';
import { SamplingStatus } from './utils';

const STATUS_MESSAGES = {
    succeeded: MESSAGES.samplingSucceeded,
    running: MESSAGES.samplingRunning,
    failed: MESSAGES.samplingFailed,
};

const STATUS_COLORS = {
    succeeded: 'success',
    running: 'info',
    failed: 'error',
} as const;

type Props = {
    status: SamplingStatus;
};

export const SamplingStatusChip: FC<Props> = ({ status }) => {
    const { formatMessage } = useSafeIntl();
    return (
        <ColorChip
            label={formatMessage(STATUS_MESSAGES[status])}
            color={STATUS_COLORS[status]}
        />
    );
};

import React, { FunctionComponent, ReactNode } from 'react';
import CancelIcon from '@mui/icons-material/Cancel';
import CheckIcon from '@mui/icons-material/Check';
import GroupsIcon from '@mui/icons-material/Groups';
import PersonIcon from '@mui/icons-material/Person';
import { useSafeIntl } from 'bluesquare-components';
import { CountTiles } from 'Iaso/components/tiles/CountTiles';
import MESSAGES from '../messages';
import { ValidationQueue, ValidationWorkflowInstanceCounts } from '../types';

type QueueKey = 'all' | ValidationQueue;

type Tile = {
    key: QueueKey;
    label: { id: string; defaultMessage: string };
    icon?: ReactNode;
    accentColor?: string;
};

const TILES: Tile[] = [
    { key: 'all', label: MESSAGES.queueAll },
    {
        key: 'awaiting_my_action',
        label: MESSAGES.queueAwaitingMyAction,
        icon: <PersonIcon fontSize="inherit" />,
    },
    {
        key: 'awaiting_others',
        label: MESSAGES.queueAwaitingOthers,
        icon: <GroupsIcon fontSize="inherit" />,
    },
    {
        key: 'handled_by_me',
        label: MESSAGES.queueHandledByMe,
        icon: <CheckIcon fontSize="inherit" color="success" />,
        accentColor: 'success.main',
    },
    {
        key: 'rejected',
        label: MESSAGES.queueRejected,
        icon: <CancelIcon fontSize="inherit" color="error" />,
        accentColor: 'error.main',
    },
];

type Props = {
    selectedQueue?: ValidationQueue;
    counts?: ValidationWorkflowInstanceCounts;
    isLoading?: boolean;
    onChange: (queue?: ValidationQueue) => void;
};

export const QueueTiles: FunctionComponent<Props> = ({
    selectedQueue,
    counts,
    isLoading = false,
    onChange,
}) => {
    const { formatMessage } = useSafeIntl();
    return (
        <CountTiles<QueueKey>
            title={formatMessage(MESSAGES.title)}
            testIdPrefix="queue-tile"
            selectedKey={selectedQueue ?? 'all'}
            isLoading={isLoading}
            onChange={key =>
                onChange(key === 'all' ? undefined : (key as ValidationQueue))
            }
            tiles={TILES.map(tile => ({
                ...tile,
                label: formatMessage(tile.label),
                count: counts?.[tile.key],
            }))}
        />
    );
};

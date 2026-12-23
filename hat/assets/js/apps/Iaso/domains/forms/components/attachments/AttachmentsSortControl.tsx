import React, { FunctionComponent, MouseEvent, useCallback } from 'react';
import ArrowDownwardOutlinedIcon from '@mui/icons-material/ArrowDownwardOutlined';
import ArrowUpwardOutlinedIcon from '@mui/icons-material/ArrowUpwardOutlined';
import EventOutlinedIcon from '@mui/icons-material/EventOutlined';
import SortByAlphaOutlinedIcon from '@mui/icons-material/SortByAlphaOutlined';
import Box from '@mui/material/Box/Box';
import IconButton from '@mui/material/IconButton/IconButton';
import ToggleButton from '@mui/material/ToggleButton/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip/Tooltip';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import { ATTACHMENTS_SORT_FIELDS, AttachmentsSortField } from '../../constants';
import MESSAGES from '../../messages';

const styles = {
    root: { display: 'flex', alignItems: 'center', gap: 1 },
    label: { color: 'text.secondary' },
    toggle: { px: 0.75, py: 0.5 },
} satisfies SxStyles;

type Sort = { field: AttachmentsSortField; desc: boolean };

export const parseAttachmentsOrder = (order: string): Sort => {
    const desc = order.startsWith('-');
    const apiField = desc ? order.slice(1) : order;
    return {
        field: apiField === ATTACHMENTS_SORT_FIELDS.name ? 'name' : 'date',
        desc,
    };
};

const toAttachmentsOrder = ({ field, desc }: Sort): string =>
    `${desc ? '-' : ''}${ATTACHMENTS_SORT_FIELDS[field]}`;

type Props = {
    order: string;
    onChange: (order: string) => void;
};

export const AttachmentsSortControl: FunctionComponent<Props> = ({
    order,
    onChange,
}) => {
    const { formatMessage } = useSafeIntl();
    const { field, desc } = parseAttachmentsOrder(order);

    const handleFieldChange = useCallback(
        (_event: MouseEvent<HTMLElement>, newField: AttachmentsSortField) => {
            if (!newField || newField === field) return;
            onChange(toAttachmentsOrder({ field: newField, desc }));
        },
        [field, desc, onChange],
    );

    const directionLabel = formatMessage(
        desc ? MESSAGES.sortDescending : MESSAGES.sortAscending,
    );

    return (
        <Box sx={styles.root}>
            <Typography variant="body2" sx={styles.label}>
                {formatMessage(MESSAGES.sortBy)}
            </Typography>
            <ToggleButtonGroup
                size="small"
                exclusive
                value={field}
                onChange={handleFieldChange}
                aria-label={formatMessage(MESSAGES.sortBy)}
            >
                <ToggleButton
                    value="date"
                    sx={styles.toggle}
                    aria-label={formatMessage(MESSAGES.sortByDate)}
                >
                    <Tooltip title={formatMessage(MESSAGES.sortByDate)}>
                        <EventOutlinedIcon fontSize="small" />
                    </Tooltip>
                </ToggleButton>
                <ToggleButton
                    value="name"
                    sx={styles.toggle}
                    aria-label={formatMessage(MESSAGES.sortByName)}
                >
                    <Tooltip title={formatMessage(MESSAGES.sortByName)}>
                        <SortByAlphaOutlinedIcon fontSize="small" />
                    </Tooltip>
                </ToggleButton>
            </ToggleButtonGroup>
            <Tooltip title={directionLabel}>
                <IconButton
                    size="small"
                    aria-label={directionLabel}
                    onClick={() =>
                        onChange(toAttachmentsOrder({ field, desc: !desc }))
                    }
                >
                    {desc ? (
                        <ArrowDownwardOutlinedIcon fontSize="small" />
                    ) : (
                        <ArrowUpwardOutlinedIcon fontSize="small" />
                    )}
                </IconButton>
            </Tooltip>
        </Box>
    );
};

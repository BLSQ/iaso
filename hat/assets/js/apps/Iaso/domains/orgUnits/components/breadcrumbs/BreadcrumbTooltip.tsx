import React, { FunctionComponent } from 'react';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import FlareIcon from '@mui/icons-material/Flare';
import HighlightOffIcon from '@mui/icons-material/HighlightOff';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import { SvgIconProps } from '@mui/material/SvgIcon';
import { useSafeIntl } from 'bluesquare-components';
import { SxStyles } from '../../../../types/general';
import { OrgUnit, OrgUnitStatus } from '../../types/orgUnit';
import { MESSAGES } from './MESSAGES';

const styles: SxStyles = {
    root: {
        display: 'flex',
        alignItems: 'flex-end',
        gap: 1.5,
    },
    details: {
        minWidth: 0,
    },
    name: {
        fontWeight: 600,
        fontSize: 13,
        lineHeight: 1.3,
    },
    type: {
        mt: 0.25,
        color: 'text.secondary',
        fontSize: 11,
        lineHeight: 1.3,
    },
    id: {
        color: 'text.secondary',
        fontSize: 11,
        lineHeight: 1.3,
    },
    status: {
        flexShrink: 0,
        height: 22,
        fontSize: 11,
        '& .MuiChip-icon': { fontSize: 14 },
        '& .MuiChip-label': { px: 0.75 },
    },
};

const STATUS_ICONS: Record<OrgUnitStatus, FunctionComponent<SvgIconProps>> = {
    VALID: CheckCircleOutlineIcon,
    NEW: FlareIcon,
    REJECTED: HighlightOffIcon,
};

const STATUS_CHIP_COLOR: Record<
    OrgUnitStatus,
    'success' | 'warning' | 'error'
> = {
    VALID: 'success',
    NEW: 'warning',
    REJECTED: 'error',
};

type BreadcrumbTooltipProps = {
    orgUnit?: OrgUnit;
};

export const BreadcrumbTooltip: FunctionComponent<BreadcrumbTooltipProps> = ({
    orgUnit,
}) => {
    const { formatMessage } = useSafeIntl();
    if (!orgUnit) return null;
    const statusMessage =
        MESSAGES[orgUnit.validation_status as keyof typeof MESSAGES];
    const StatusIcon = STATUS_ICONS[orgUnit.validation_status];
    const statusLabel = statusMessage
        ? formatMessage(statusMessage)
        : orgUnit.validation_status;
    return (
        <Box sx={styles.root}>
            <Box sx={styles.details}>
                <Box sx={styles.name}>{orgUnit.name}</Box>
                <Box sx={styles.type}>{orgUnit.org_unit_type_name}</Box>
                <Box sx={styles.id}>Id {orgUnit.id}</Box>
            </Box>
            {statusLabel && (
                <Chip
                    size="small"
                    variant="outlined"
                    color={
                        STATUS_CHIP_COLOR[orgUnit.validation_status] ??
                        'default'
                    }
                    icon={StatusIcon ? <StatusIcon /> : undefined}
                    label={statusLabel}
                    sx={styles.status}
                />
            )}
        </Box>
    );
};

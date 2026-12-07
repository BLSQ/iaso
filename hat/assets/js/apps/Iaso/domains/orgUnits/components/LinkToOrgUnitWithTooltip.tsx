import React, { FunctionComponent } from 'react';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import FlareIcon from '@mui/icons-material/Flare';
import HighlightOffIcon from '@mui/icons-material/HighlightOff';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Tooltip from '@mui/material/Tooltip';
import { SvgIconProps } from '@mui/material/SvgIcon';
import { makeRedirectionUrl, useSafeIntl } from 'bluesquare-components';
import { defineMessages } from 'react-intl';
import { IconVariant, LinkTo, SizeType } from '../../../components/nav/LinkTo';
import { baseUrls } from '../../../constants/urls';
import { ORG_UNITS } from '../../../utils/permissions';
import { useCurrentUser } from '../../../utils/usersUtils';
import { userHasPermission } from '../../users/utils';
import { OrgUnit, OrgUnitStatus } from '../types/orgUnit';

const MESSAGES = defineMessages({
    NEW: {
        defaultMessage: 'New',
        id: 'iaso.label.new',
    },
    REJECTED: {
        defaultMessage: 'Rejected',
        id: 'iaso.label.rejected',
    },
    VALID: {
        defaultMessage: 'Valid',
        id: 'iaso.label.valid',
    },
    details: {
        defaultMessage: 'Details',
        id: 'iaso.label.details',
    },
});

type Props = {
    orgUnit?: OrgUnit;
    useIcon?: boolean;
    className?: string;
    replace?: boolean;
    iconSize?: SizeType;
    size?: SizeType;
    icon?: IconVariant;
    linkStyle?: React.CSSProperties;
    params?: Record<string, string>;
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

type TooltipTitleProps = {
    orgUnit?: OrgUnit;
};

const TooltipTitle: FunctionComponent<TooltipTitleProps> = ({ orgUnit }) => {
    const { formatMessage } = useSafeIntl();
    if (!orgUnit) return null;
    const statusMessage =
        MESSAGES[orgUnit.validation_status as keyof typeof MESSAGES];
    const StatusIcon = STATUS_ICONS[orgUnit.validation_status];
    const statusLabel = statusMessage
        ? formatMessage(statusMessage)
        : orgUnit.validation_status;
    return (
        <Box sx={{ display: 'flex', alignItems: 'flex-end', gap: 1.5 }}>
            <Box sx={{ minWidth: 0 }}>
                <Box sx={{ fontWeight: 600, fontSize: 13, lineHeight: 1.3 }}>
                    {orgUnit.name}
                </Box>
                <Box
                    sx={{
                        mt: 0.25,
                        color: 'text.secondary',
                        fontSize: 11,
                        lineHeight: 1.3,
                    }}
                >
                    {orgUnit.org_unit_type_name}
                </Box>
                <Box
                    sx={{
                        color: 'text.secondary',
                        fontSize: 11,
                        lineHeight: 1.3,
                    }}
                >
                    Id {orgUnit.id}
                </Box>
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
                    sx={{
                        flexShrink: 0,
                        height: 22,
                        fontSize: 11,
                        '& .MuiChip-icon': { fontSize: 14 },
                        '& .MuiChip-label': { px: 0.75 },
                    }}
                />
            )}
        </Box>
    );
};

export const LinkToOrgUnitWithTooltip: FunctionComponent<Props> = ({
    orgUnit,
    useIcon,
    className,
    replace,
    iconSize,
    size,
    icon,
    linkStyle,
    params,
}) => {
    const user = useCurrentUser();
    const condition = userHasPermission(ORG_UNITS, user) && Boolean(orgUnit);
    const url = makeRedirectionUrl(
        `${baseUrls.orgUnitDetails}/orgUnitId/${orgUnit?.id}`,
        params,
    );
    const text = orgUnit?.name;

    return (
        <Tooltip
            placement="bottom-start"
            title={<TooltipTitle orgUnit={orgUnit} />}
            slotProps={{
                tooltip: {
                    sx: {
                        bgcolor: 'background.paper',
                        color: 'text.primary',
                        boxShadow: 2,
                        p: 1,
                    },
                },
            }}
        >
            <Box component="span">
                <LinkTo
                    condition={condition}
                    url={url}
                    useIcon={useIcon}
                    className={className}
                    replace={replace}
                    size={size}
                    iconSize={iconSize}
                    text={text}
                    tooltipMessage={MESSAGES.details}
                    icon={icon}
                    linkStyle={linkStyle}
                />
            </Box>
        </Tooltip>
    );
};

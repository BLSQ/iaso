import React, { FunctionComponent } from 'react';
import Box from '@mui/material/Box';
import Tooltip from '@mui/material/Tooltip';
import { makeRedirectionUrl } from 'bluesquare-components';
import { IconVariant, LinkTo, SizeType } from '../../../components/nav/LinkTo';
import { baseUrls } from '../../../constants/urls';
import { SxStyles } from '../../../types/general';
import { ORG_UNITS } from '../../../utils/permissions';
import { useCurrentUser } from '../../../utils/usersUtils';
import { userHasPermission } from '../../users/utils';
import { OrgUnit } from '../types/orgUnit';
import { BreadcrumbTooltip } from './breadcrumbs/BreadcrumbTooltip';
import { MESSAGES } from './breadcrumbs/MESSAGES';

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

const styles: SxStyles = {
    tooltip: {
        bgcolor: 'background.paper',
        color: 'text.primary',
        boxShadow: 2,
        p: 1,
    },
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
            title={<BreadcrumbTooltip orgUnit={orgUnit} />}
            slotProps={{
                tooltip: {
                    sx: styles.tooltip,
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

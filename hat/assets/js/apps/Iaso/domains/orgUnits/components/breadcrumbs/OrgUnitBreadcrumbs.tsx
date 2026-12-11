import React, { FunctionComponent } from 'react';
import Breadcrumbs from '@mui/material/Breadcrumbs/Breadcrumbs';
import Typography from '@mui/material/Typography/Typography';
import { SxStyles } from '../../../../types/general';
import { OrgUnit } from '../../types/orgUnit';
import { LinkToOrgUnitWithTooltip } from '../LinkToOrgUnitWithTooltip';
import { useOrgUnitBreadCrumbs } from './utils';

const styles: SxStyles = {
    breadcrumbs: {
        '& a, & .MuiTypography-root': {
            display: 'inline-block',
            maxWidth: '30ch',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
            verticalAlign: 'bottom',
        },
    },
};

type Props = {
    separator?: string;
    orgUnit: OrgUnit;
    replace?: boolean;
    params?: Record<string, string>;
    defaultColor?: string;
};

export const OrgUnitBreadcrumbs: FunctionComponent<Props> = ({
    separator = '>',
    orgUnit,
    replace = true,
    params,
    defaultColor = 'inherit',
}) => {
    const breadcrumbs = useOrgUnitBreadCrumbs({ orgUnit });
    return (
        <Breadcrumbs
            separator={separator}
            sx={{
                color: defaultColor,
                ...styles.breadcrumbs,
            }}
        >
            {React.Children.toArray(
                breadcrumbs.map((ou, index) => {
                    if (index === breadcrumbs.length - 1) {
                        return (
                            <Typography component="span">{ou.name}</Typography>
                        );
                    }
                    return (
                        <LinkToOrgUnitWithTooltip
                            orgUnit={ou}
                            replace={replace}
                            params={params}
                            linkStyle={{ color: defaultColor }}
                        />
                    );
                }),
            )}
        </Breadcrumbs>
    );
};

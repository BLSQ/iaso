import React, { FunctionComponent } from 'react';
import Breadcrumbs from '@mui/material/Breadcrumbs/Breadcrumbs';
import Typography from '@mui/material/Typography/Typography';
import { useOrgUnitBreadCrumbs } from '../../orgUnits/components/breadcrumbs/utils';
import { OrgUnit } from '../../orgUnits/types/orgUnit';
import { LinkToRegistry } from './LinkToRegistry';

const defaultStyles: Record<string, React.CSSProperties> = {
    link: { color: 'mediumGray.main' },
};
type Props = {
    separator?: string;
    orgUnit: OrgUnit;
    params?: Record<string, string>;
    replace?: boolean;
};

export const OrgUnitBreadcrumbs: FunctionComponent<Props> = ({
    separator = '>',
    orgUnit,
    params = {},
    replace = true,
}) => {
    const breadcrumbs = useOrgUnitBreadCrumbs({ orgUnit });
    return (
        <Breadcrumbs separator={separator}>
            {React.Children.toArray(
                breadcrumbs.map((ou, index) => {
                    if (index === breadcrumbs.length - 1) {
                        return (
                            <Typography component="span" color="primary">
                                {ou.name}
                            </Typography>
                        );
                    }

                    return (
                        <LinkToRegistry
                            orgUnit={ou}
                            replace={replace}
                            params={params}
                            linkStyle={defaultStyles.link}
                        />
                    );
                }),
            )}
        </Breadcrumbs>
    );
};

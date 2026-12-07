import { useCallback, useMemo } from 'react';
import { useTheme } from '@mui/material/styles';
import { OrgUnit } from '../../types/orgUnit';
import { OrgUnitStatus } from '../../types/orgUnit';

type BreadCrumbsArgs = {
    orgUnit?: OrgUnit;
    list?: OrgUnit[];
};

export const getBreadcrumbs = ({
    orgUnit,
    list = [],
}: BreadCrumbsArgs): OrgUnit[] => {
    if (!orgUnit) return list;
    if (list.length === 0) {
        list.push(orgUnit);
    }
    if (!orgUnit.parent) {
        return list;
    }
    list.push(orgUnit.parent as OrgUnit);
    return getBreadcrumbs({
        orgUnit: orgUnit.parent as OrgUnit,
        list,
    });
};

type UseOrgUnitBreadCrumbsArgs = {
    orgUnit?: OrgUnit;
};

export const useOrgUnitBreadCrumbs = ({
    orgUnit,
}: UseOrgUnitBreadCrumbsArgs): OrgUnit[] => {
    return useMemo(() => {
        return getBreadcrumbs({ orgUnit }).reverse();
    }, [orgUnit]);
};

export const useGetValidationStatusColor = (
    defaultColor = 'inherit',
): ((validationStatus?: OrgUnitStatus) => string) => {
    const theme = useTheme();
    return useCallback(
        (validationStatus?: OrgUnitStatus) => {
            switch (validationStatus) {
                case 'NEW':
                    return theme.palette.warning.main;
                case 'VALID':
                    return theme.palette.success.main;
                case 'REJECTED':
                    return theme.palette.error.main;
                default:
                    return defaultColor ?? theme.palette.text.primary;
            }
        },
        [theme, defaultColor],
    );
};

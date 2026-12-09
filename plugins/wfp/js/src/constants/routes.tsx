import React from 'react';
import { RoutePath } from 'Iaso/constants/routes';
import { Redirection } from 'Iaso/routing/types';
import { Beneficiaries } from '../domains/beneficiaries';
import { DEFAULT_PAGE_SIZE } from '../domains/beneficiaries/components/TableList';
import { getDefaultFilters } from '../domains/beneficiaries/utils';
import {
    WFP_BENEFICIARY_EXPORT,
    WFP_BENEFICIARY_EXTRACTION,
} from './permissions';
import { baseUrls } from './urls';

export const wfpBeneficiariesPath: RoutePath = {
    baseUrl: baseUrls.wfpBeneficiaries,
    routerUrl: `${baseUrls.wfpBeneficiaries}/*`,
    element: <Beneficiaries page="export" />,
    permissions: [WFP_BENEFICIARY_EXPORT],
};

export const wfpBeneficiaryExtractionPath: RoutePath = {
    baseUrl: baseUrls.wfpBeneficiaryExtraction,
    routerUrl: `${baseUrls.wfpBeneficiaryExtraction}/*`,
    element: <Beneficiaries page="extraction" />,
    permissions: [WFP_BENEFICIARY_EXTRACTION],
};

export const routes: RoutePath[] = [
    wfpBeneficiariesPath,
    wfpBeneficiaryExtractionPath,
];

// The url params of the given filters, e.g. "/category/new_admissions/visit_date_after/26-11-2026"
const filtersPath = (filters: Record<string, string | undefined>): string =>
    Object.entries(filters)
        .filter(([, value]) => value)
        .map(([key, value]) => `/${key}/${value}`)
        .join('');

// Opened without any param (e.g. from the menu), the Beneficiary Export page shows the default filters
export const redirections: Redirection[] = [
    {
        path: `/${baseUrls.wfpBeneficiaries}`,
        to: `/${baseUrls.wfpBeneficiaries}${filtersPath(getDefaultFilters())}/pageSize/${DEFAULT_PAGE_SIZE}/page/1`,
    },
];

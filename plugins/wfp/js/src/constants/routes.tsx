import React from 'react';
import { makeRedirectionUrl } from 'bluesquare-components';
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

export const redirections: Redirection[] = [
    {
        path: `/${baseUrls.wfpBeneficiaries}`,
        to: makeRedirectionUrl(baseUrls.wfpBeneficiaries, {
            ...getDefaultFilters(),
            pageSize: DEFAULT_PAGE_SIZE,
            page: 1,
        }),
    },
];

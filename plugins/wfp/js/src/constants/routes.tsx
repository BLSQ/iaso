import React from 'react';
import { RoutePath } from 'Iaso/constants/routes';
import { Beneficiaries } from '../domains/beneficiaries';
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

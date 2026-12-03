import {
    RouteConfig,
    extractParams,
    extractParamsConfig,
    extractUrls,
} from 'Iaso/constants/urls';
import { paginationPathParams } from 'Iaso/routing/common';

export const BENEFICIARY_FILTER_KEYS = [
    'entity_type',
    'category',
    'programme',
    'org_unit_group',
    'facility',
    'search',
    'visit_date_after',
    'visit_date_before',
    'home_visit',
    'referral',
] as const;

const beneficiaryParams = [
    'accountId',
    ...BENEFICIARY_FILTER_KEYS,
    ...paginationPathParams,
];

export const RouteConfigs: Record<string, RouteConfig> = {
    wfpBeneficiaries: {
        url: 'entities/wfp-beneficiaries',
        params: beneficiaryParams,
    },
    wfpBeneficiaryExtraction: {
        url: 'entities/wfp-beneficiary-extraction',
        params: beneficiaryParams,
    },
};

export type BaseUrls = {
    wfpBeneficiaries: string;
    wfpBeneficiaryExtraction: string;
};
export const baseUrls = extractUrls(RouteConfigs) as BaseUrls;
export const baseParams = extractParams(RouteConfigs);
export const paramsConfig = extractParamsConfig(RouteConfigs);

import { baseUrls } from '../../constants/urls';
import MESSAGES from './messages';
import { ExportKind } from './types';

export type BeneficiaryPage = 'export' | 'extraction';

type BeneficiaryPageConfig = {
    baseUrl: string;
    title: { id: string; defaultMessage: string };
    exports: ExportKind[];
    withDetails: boolean;
    withOutcomeFilters: boolean;
    exportsRequirePeriod: boolean;
    eligibleOnly: boolean;
};

// The two pages list the same beneficiaries with differents filters, each with its own permission
export const BENEFICIARY_PAGES: Record<BeneficiaryPage, BeneficiaryPageConfig> =
    {
        export: {
            baseUrl: baseUrls.wfpBeneficiaries,
            title: MESSAGES.beneficiaryExport,
            exports: ['eligible'],
            withDetails: false,
            withOutcomeFilters: false,
            exportsRequirePeriod: false,
            eligibleOnly: true,
        },
        extraction: {
            baseUrl: baseUrls.wfpBeneficiaryExtraction,
            title: MESSAGES.beneficiaryManagement,
            exports: ['raw', 'coda'],
            withDetails: true,
            withOutcomeFilters: true,
            exportsRequirePeriod: true,
            eligibleOnly: false,
        },
    };

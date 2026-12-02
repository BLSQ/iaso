import { defineMessages } from 'react-intl';

export const WFP_BENEFICIARY_EXPORT = 'iaso_wfp_beneficiary_export';
export const WFP_BENEFICIARY_EXTRACTION = 'iaso_wfp_beneficiary_extraction';

export const permissionsMessages = defineMessages({
    [WFP_BENEFICIARY_EXPORT]: {
        id: 'iaso.permissions.iaso_wfp_beneficiary_export',
        defaultMessage: 'Export WFP beneficiaries',
    },
    [`${WFP_BENEFICIARY_EXPORT}_tooltip`]: {
        id: 'iaso.permissions.iaso_wfp_beneficiary_export_tooltip',
        defaultMessage:
            'Allows to see the beneficiaries computed by the WFP ETL and to export the eligible beneficiaries',
    },
    [WFP_BENEFICIARY_EXTRACTION]: {
        id: 'iaso.permissions.iaso_wfp_beneficiary_extraction',
        defaultMessage: 'Extract WFP beneficiaries data',
    },
    [`${WFP_BENEFICIARY_EXTRACTION}_tooltip`]: {
        id: 'iaso.permissions.iaso_wfp_beneficiary_extraction_tooltip',
        defaultMessage:
            'Allows to see the beneficiaries computed by the WFP ETL with their data, and to extract them (CODA 2.0 and raw data). Personal data is only extracted with the permission to view it',
    },
});

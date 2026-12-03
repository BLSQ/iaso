import React from 'react';
import AssignmentIndIcon from '@mui/icons-material/AssignmentInd';
import ManageSearchIcon from '@mui/icons-material/ManageSearch';
import { MenuItem } from 'Iaso/domains/app/types';
import MESSAGES from '../domains/beneficiaries/messages';
import { wfpBeneficiariesPath, wfpBeneficiaryExtractionPath } from './routes';

// The "entities" key adds the sub menu to the Entities menu of IASO
export const menu: MenuItem[] = [
    {
        label: MESSAGES.entities,
        key: 'entities',
        subMenu: [
            {
                label: MESSAGES.beneficiaryExport,
                key: 'wfp-beneficiaries',
                permissions: wfpBeneficiariesPath.permissions,
                icon: props => <AssignmentIndIcon {...props} />,
            },
            {
                label: MESSAGES.beneficiaryExtraction,
                key: 'wfp-beneficiary-extraction',
                permissions: wfpBeneficiaryExtractionPath.permissions,
                icon: props => <ManageSearchIcon {...props} />,
            },
        ],
    },
];

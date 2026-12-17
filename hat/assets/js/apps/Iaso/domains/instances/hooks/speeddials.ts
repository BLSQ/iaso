import { UseQueryResult } from 'react-query';
import { createSearchParamsWithArray } from 'Iaso/libs/utils';
import snackMessages from '../../../components/snackBars/messages';
import { getRequest } from '../../../libs/Api';
import { useSnackQuery } from '../../../libs/apiHooks';

type FormOrgUnitTypes = {
    org_unit_type_ids: number[];
    period_type: string | null;
    id: number;
};

export type FormDef = {
    orgUnitTypeIds: number[];
    periodType: string | null;
    id: number;
};

// TODO move to hooks.js
export const useGetFormDefForInstance = (
    formId: number | string | undefined,
): UseQueryResult<FormDef, Error> => {
    const queryString = createSearchParamsWithArray({
        fields: ['org_unit_type_ids', 'period_type'].join(','),
    }).toString();
    return useSnackQuery(
        ['forms', formId, 'org_unit_types'],
        () => getRequest(`/api/forms/${formId}/?${queryString}`),
        snackMessages.fetchFormError,
        {
            enabled: Boolean(formId),
            retry: false,
            select: (data: FormOrgUnitTypes): FormDef => {
                return {
                    id: data.id,
                    orgUnitTypeIds: data.org_unit_type_ids ?? [],
                    periodType: data.period_type,
                };
            },
        },
    );
};

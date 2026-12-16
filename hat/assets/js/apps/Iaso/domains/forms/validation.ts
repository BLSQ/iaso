import { useMemo } from 'react';
import { array, boolean, mixed, number, object, string } from 'yup';
import { useAPIErrorValidator } from 'Iaso/libs/validation';
import { ValidationError } from 'Iaso/types/utils';
import { NO_PERIOD } from '../periods/constants';
import { FormValues } from './types/forms';

const REQUIRED = 'requiredField';
const GRACE_PERIOD_DAYS_INVALID = 'gracePeriodDaysInvalid';

const hasPeriod = (periodType?: string | null): boolean =>
    Boolean(periodType) && periodType !== NO_PERIOD;

export const useFormDetailValidation = (
    errors: ValidationError = {},
    payload: Partial<FormValues>,
) => {
    const apiValidator = useAPIErrorValidator<Partial<FormValues>>(
        errors,
        payload,
    );

    return useMemo(
        () =>
            object().shape({
                name: string()
                    .trim()
                    .nullable()
                    .required(REQUIRED)
                    .test(apiValidator('name')),
                project_ids: array()
                    .of(number())
                    .min(1, REQUIRED)
                    .required(REQUIRED)
                    .test(apiValidator('project_ids')),
                org_unit_type_ids: array()
                    .of(number())
                    .test(apiValidator('org_unit_type_ids')),
                org_unit_group_ids: array()
                    .of(number())
                    .test(apiValidator('org_unit_group_ids')),
                period_type: string()
                    .nullable()
                    .test(apiValidator('period_type')),
                periods_before_allowed: number()
                    .nullable()
                    .when('period_type', {
                        is: hasPeriod,
                        then: schema => schema.required(REQUIRED),
                    })
                    .test(apiValidator('periods_before_allowed')),
                periods_after_allowed: number()
                    .nullable()
                    .when('period_type', {
                        is: hasPeriod,
                        then: schema => schema.required(REQUIRED),
                    })
                    .test(apiValidator('periods_after_allowed')),
                single_per_period: boolean()
                    .nullable()
                    .when('period_type', {
                        is: hasPeriod,
                        then: schema => schema.required(REQUIRED),
                    })
                    .test(apiValidator('single_per_period')),
                promptness_grace_period_days: number()
                    .nullable()
                    .when('track_promptness', {
                        is: true,
                        then: schema =>
                            schema
                                .required(GRACE_PERIOD_DAYS_INVALID)
                                .min(0, GRACE_PERIOD_DAYS_INVALID),
                    })
                    .test(apiValidator('promptness_grace_period_days')),
                device_field: string()
                    .nullable()
                    .test(apiValidator('device_field')),
                location_field: string()
                    .nullable()
                    .test(apiValidator('location_field')),
                label_keys: array()
                    .of(string())
                    .test(apiValidator('label_keys')),
                summary_fields: array()
                    .of(string())
                    .test(apiValidator('summary_fields')),
                non_pii_fields: array()
                    .of(string())
                    .nullable()
                    .test(apiValidator('non_pii_fields')),
                change_request_mode: string()
                    .nullable()
                    .test(apiValidator('change_request_mode')),
                derived: boolean().nullable().test(apiValidator('derived')),
                validation_workflow: number()
                    .nullable()
                    .test(apiValidator('validation_workflow')),
                legend_threshold: mixed()
                    .nullable()
                    .test(apiValidator('legend_threshold')),
            }),
        [apiValidator],
    );
};

import { renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ValidationError } from 'yup';
import { PERIOD_TYPE_MONTH } from '../periods/constants';
import { useFormDetailValidation } from './validation';

const validValues = {
    name: 'My form',
    project_ids: [1],
    org_unit_type_ids: [],
    org_unit_group_ids: [],
    period_type: undefined,
    periods_before_allowed: 0,
    periods_after_allowed: 0,
    single_per_period: false,
    device_field: 'deviceid',
    location_field: '',
    label_keys: [],
    summary_fields: [],
    non_pii_fields: null,
    change_request_mode: 'CR_MODE_NONE',
    derived: false,
    validation_workflow: null,
    legend_threshold: null,
};

const getSchema = (errors = {}, payload = {}) =>
    renderHook(() => useFormDetailValidation(errors, payload)).result.current;

const getValidationErrors = async (
    values: Record<string, any>,
    errors = {},
    payload = {},
): Promise<Record<string, string>> => {
    try {
        await getSchema(errors, payload).validate(values, {
            abortEarly: false,
        });
        return {};
    } catch (error) {
        return Object.fromEntries(
            (error as ValidationError).inner.map(({ path, message }) => [
                path,
                message,
            ]),
        );
    }
};

describe('useFormDetailValidation', () => {
    it('accepts a valid form', async () => {
        expect(await getValidationErrors(validValues)).toEqual({});
    });

    it('requires a name', async () => {
        expect(
            await getValidationErrors({ ...validValues, name: '  ' }),
        ).toEqual({ name: 'requiredField' });
    });

    it('requires at least one project', async () => {
        expect(
            await getValidationErrors({ ...validValues, project_ids: [] }),
        ).toEqual({ project_ids: 'requiredField' });
    });

    it('does not require the period fields for a form without period', async () => {
        expect(
            await getValidationErrors({
                ...validValues,
                periods_before_allowed: null,
                periods_after_allowed: null,
                single_per_period: null,
            }),
        ).toEqual({});
    });

    it('requires the period fields for a form with a period', async () => {
        expect(
            await getValidationErrors({
                ...validValues,
                period_type: PERIOD_TYPE_MONTH,
                periods_before_allowed: null,
                periods_after_allowed: null,
                single_per_period: null,
            }),
        ).toEqual({
            periods_before_allowed: 'requiredField',
            periods_after_allowed: 'requiredField',
            single_per_period: 'requiredField',
        });
    });

    it.each([null, -1])(
        'requires 0 or more grace days when tracking promptness, not %s',
        async days => {
            expect(
                await getValidationErrors({
                    ...validValues,
                    period_type: PERIOD_TYPE_MONTH,
                    track_promptness: true,
                    promptness_grace_period_days: days,
                }),
            ).toEqual({
                promptness_grace_period_days: 'gracePeriodDaysInvalid',
            });
        },
    );

    it.each([0, 1000])(
        'accepts %s grace days when tracking promptness',
        async days => {
            expect(
                await getValidationErrors({
                    ...validValues,
                    period_type: PERIOD_TYPE_MONTH,
                    track_promptness: true,
                    promptness_grace_period_days: days,
                }),
            ).toEqual({});
        },
    );

    it('does not require grace days when not tracking promptness', async () => {
        expect(
            await getValidationErrors({
                ...validValues,
                period_type: PERIOD_TYPE_MONTH,
                track_promptness: false,
                promptness_grace_period_days: null,
            }),
        ).toEqual({});
    });

    it('displays the API error while the field keeps the value sent to the API', async () => {
        const apiError = 'Form with this name already exists.';
        const payload = { name: 'Duplicate' };
        expect(
            await getValidationErrors(
                { ...validValues, name: 'Duplicate' },
                { name: apiError },
                payload,
            ),
        ).toEqual({ name: apiError });
        expect(
            await getValidationErrors(
                { ...validValues, name: 'Another name' },
                { name: apiError },
                payload,
            ),
        ).toEqual({});
    });
});

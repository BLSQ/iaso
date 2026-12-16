import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import {
    NO_PERIOD,
    PERIOD_TYPE_MONTH,
    PERIOD_TYPE_WEEK,
} from '../../periods/constants';
import { FormValues } from '../types/forms';
import { FormPeriodDeadline } from './FormPeriodDeadline';

vi.mock('./FormSubmissionDeadline', () => ({
    FormSubmissionDeadline: () => null,
}));

vi.mock('../../../components/forms/InputComponent', () => ({
    default: ({
        keyValue,
        onChange,
        value,
        disabled,
        helperText,
    }: Record<string, any>) => (
        <div>
            <input
                data-testid={`input-field-${keyValue}`}
                disabled={Boolean(disabled)}
                value={value ?? ''}
                onChange={event => onChange(keyValue, event.target.value)}
            />
            {helperText && <span>{helperText}</span>}
        </div>
    ),
}));

const makeValues = (overrides: Partial<FormValues> = {}): FormValues =>
    ({
        period_type: PERIOD_TYPE_MONTH,
        single_per_period: true,
        periods_before_allowed: 2,
        periods_after_allowed: 1,
        promptness_grace_period_days: 10,
        ...overrides,
    }) as FormValues;

const renderPeriodDeadline = (
    values: FormValues,
    setFieldValue = vi.fn(),
    originalSinglePerPeriod = true,
) => {
    renderWithThemeAndIntlProvider(
        <FormPeriodDeadline
            values={values}
            setFieldValue={setFieldValue}
            getErrors={() => []}
            originalSinglePerPeriod={originalSinglePerPeriod}
        />,
    );
    return setFieldValue;
};

const changeInput = (keyValue: string, value: string) =>
    fireEvent.change(screen.getByTestId(`input-field-${keyValue}`), {
        target: { value },
    });

describe('FormPeriodDeadline', () => {
    it('renders the period card with its fields', () => {
        renderPeriodDeadline(makeValues());
        expect(screen.getByText('Period')).toBeInTheDocument();
        expect(
            screen.getByText('How often this form is collected.'),
        ).toBeInTheDocument();
        expect(screen.getByTestId('input-field-period_type')).toHaveValue(
            PERIOD_TYPE_MONTH,
        );
        expect(screen.getByTestId('input-field-single_per_period')).toHaveValue(
            'true',
        );

        expect(
            screen.getByLabelText(
                'Only one submission allowed per org unit and period',
            ),
        ).toBeInTheDocument();
    });

    it('disables single per period when the form has no period type', () => {
        renderPeriodDeadline(
            makeValues({ period_type: null, single_per_period: false }),
        );
        expect(screen.getByTestId('input-field-period_type')).toHaveValue(
            NO_PERIOD,
        );
        expect(
            screen.getByTestId('input-field-single_per_period'),
        ).toBeDisabled();
    });

    it('displays the periods before and after', () => {
        renderPeriodDeadline(makeValues());
        expect(
            screen.getByTestId('input-field-periods_before_allowed'),
        ).toHaveValue('2');
        expect(
            screen.getByTestId('input-field-periods_after_allowed'),
        ).toHaveValue('1');
    });

    it('disables the periods before and after when the form has no period type', () => {
        renderPeriodDeadline(
            makeValues({
                period_type: null,
                periods_before_allowed: 0,
                periods_after_allowed: 0,
            }),
        );
        expect(
            screen.getByTestId('input-field-periods_before_allowed'),
        ).toBeDisabled();
        expect(
            screen.getByTestId('input-field-periods_after_allowed'),
        ).toBeDisabled();
    });

    it('sets the periods before and after', () => {
        const setFieldValue = renderPeriodDeadline(makeValues());
        changeInput('periods_before_allowed', '4');
        expect(setFieldValue).toHaveBeenCalledWith(
            'periods_before_allowed',
            '4',
        );
        changeInput('periods_after_allowed', '');
        expect(setFieldValue).toHaveBeenCalledWith(
            'periods_after_allowed',
            null,
        );
    });

    it('sets single per period as a boolean', () => {
        const setFieldValue = renderPeriodDeadline(makeValues());
        changeInput('single_per_period', 'false');
        expect(setFieldValue).toHaveBeenCalledWith('single_per_period', false);
    });

    it('resets the period settings when removing the period type', () => {
        const setFieldValue = renderPeriodDeadline(makeValues());
        changeInput('period_type', NO_PERIOD);
        expect(setFieldValue).toHaveBeenCalledWith('period_type', null);
        expect(setFieldValue).toHaveBeenCalledWith('single_per_period', false);
        expect(setFieldValue).toHaveBeenCalledWith('periods_before_allowed', 0);
        expect(setFieldValue).toHaveBeenCalledWith('periods_after_allowed', 0);
        expect(setFieldValue).toHaveBeenCalledWith(
            'promptness_grace_period_days',
            null,
        );
        expect(setFieldValue).toHaveBeenCalledWith('track_promptness', false);
    });

    it('sets the default period settings when adding a period type', () => {
        const setFieldValue = renderPeriodDeadline(
            makeValues({ period_type: null, single_per_period: false }),
        );
        changeInput('period_type', PERIOD_TYPE_MONTH);
        expect(setFieldValue).toHaveBeenCalledWith(
            'period_type',
            PERIOD_TYPE_MONTH,
        );
        expect(setFieldValue).toHaveBeenCalledWith('single_per_period', true);
        expect(setFieldValue).toHaveBeenCalledWith('periods_before_allowed', 3);
        expect(setFieldValue).toHaveBeenCalledWith('periods_after_allowed', 3);
    });

    it('keeps the period settings when changing the period type', () => {
        const setFieldValue = renderPeriodDeadline(makeValues());
        changeInput('period_type', PERIOD_TYPE_WEEK);
        expect(setFieldValue).toHaveBeenCalledTimes(1);
        expect(setFieldValue).toHaveBeenCalledWith(
            'period_type',
            PERIOD_TYPE_WEEK,
        );
    });
});

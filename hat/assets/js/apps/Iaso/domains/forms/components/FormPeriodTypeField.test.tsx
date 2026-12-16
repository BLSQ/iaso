import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { PERIOD_TYPE_MONTH } from '../../periods/constants';
import { FormPeriodTypeField } from './FormPeriodTypeField';

describe('FormPeriodTypeField', () => {
    it('displays the period type as a read-only value', () => {
        renderWithThemeAndIntlProvider(
            <FormPeriodTypeField periodType={PERIOD_TYPE_MONTH} />,
        );
        const input = screen.getByRole('textbox', { name: 'Period type' });
        expect(input).toHaveValue('Month');
        expect(input).toBeDisabled();
    });

    it('displays "No period" when the form has no period type', () => {
        renderWithThemeAndIntlProvider(
            <FormPeriodTypeField periodType={null} />,
        );
        expect(
            screen.getByRole('textbox', { name: 'Period type' }),
        ).toHaveValue('No period');
    });

    it('calls onEditPeriodType when clicking on the edit link', () => {
        const onEditPeriodType = vi.fn();
        renderWithThemeAndIntlProvider(
            <FormPeriodTypeField
                periodType={PERIOD_TYPE_MONTH}
                onEditPeriodType={onEditPeriodType}
            />,
        );
        fireEvent.click(screen.getByText('Edit the Period type'));
        expect(onEditPeriodType).toHaveBeenCalledTimes(1);
    });
});

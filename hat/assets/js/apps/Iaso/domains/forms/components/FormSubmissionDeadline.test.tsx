import React from 'react';
import { fireEvent, screen, within } from '@testing-library/react';
import moment from 'moment';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { PERIOD_TYPE_MONTH } from '../../periods/constants';
import { FormValues } from '../types/forms';
import { FormSubmissionDeadline } from './FormSubmissionDeadline';

vi.mock('../hooks/useGetPromptnessDefaultParentId', () => ({
    useGetPromptnessDefaultParentId: () => '1',
}));

vi.mock('../../../components/DisplayIfUserHasPerm', () => ({
    DisplayIfUserHasPerm: ({ children }: { children: React.ReactNode }) =>
        children,
}));

vi.mock('../../../components/nav/LinkWithLocationForwardRef', () => {
    const LinkWithLocationForwardRef = React.forwardRef<
        HTMLAnchorElement,
        { to: string; children: React.ReactNode }
    >(({ to, children, ...props }, ref) => (
        <a ref={ref} href={to} {...props}>
            {children}
        </a>
    ));
    LinkWithLocationForwardRef.displayName = 'LinkWithLocationForwardRef';
    return { LinkWithLocationForwardRef };
});

vi.mock('../../../components/forms/InputComponent', () => ({
    default: ({ keyValue, onChange, value }: Record<string, any>) => (
        <input
            data-testid={`input-field-${keyValue}`}
            value={value ?? ''}
            onChange={event => onChange(keyValue, event.target.value)}
        />
    ),
}));

const date = (value: string) => moment(value).format('L');

const makeValues = (overrides: Partial<FormValues> = {}): FormValues =>
    ({
        period_type: PERIOD_TYPE_MONTH,
        track_promptness: true,
        promptness_grace_period_days: 10,
        ...overrides,
    }) as FormValues;

const renderDeadline = (
    values: FormValues,
    {
        hasPeriod = true,
        formId,
        savedPromptnessPeriodType,
    }: {
        hasPeriod?: boolean;
        formId?: number;
        savedPromptnessPeriodType?: string;
    } = {},
) => {
    const setFieldValue = vi.fn();
    renderWithThemeAndIntlProvider(
        <FormSubmissionDeadline
            values={values}
            setFieldValue={setFieldValue}
            getErrors={() => []}
            formId={formId}
            hasPeriod={hasPeriod}
            savedPromptnessPeriodType={savedPromptnessPeriodType}
        />,
    );
    return setFieldValue;
};

describe('FormSubmissionDeadline', () => {
    beforeEach(() => {
        vi.useFakeTimers({ toFake: ['Date'] });
        vi.setSystemTime(new Date(2026, 8, 15));
    });

    afterEach(() => {
        vi.useRealTimers();
    });

    it('shows only the switch when promptness is not tracked', () => {
        renderDeadline(
            makeValues({
                track_promptness: false,
                promptness_grace_period_days: null,
            }),
        );
        expect(screen.getByText('Submission deadline')).toBeInTheDocument();
        expect(screen.getByTestId('track_promptness')).not.toBeChecked();
        expect(
            screen.queryByTestId('input-field-promptness_grace_period_days'),
        ).not.toBeInTheDocument();
        expect(screen.queryByText('View promptness')).not.toBeInTheDocument();
    });

    it('turns promptness tracking on', () => {
        const setFieldValue = renderDeadline(
            makeValues({
                track_promptness: false,
                promptness_grace_period_days: null,
            }),
        );
        fireEvent.click(screen.getByTestId('track_promptness'));
        expect(setFieldValue).toHaveBeenCalledWith('track_promptness', true);
        expect(setFieldValue).toHaveBeenCalledWith(
            'promptness_grace_period_days',
            0,
        );
    });

    it('keeps the days when turning promptness tracking on again', () => {
        const setFieldValue = renderDeadline(
            makeValues({
                track_promptness: false,
                promptness_grace_period_days: 7,
            }),
        );
        fireEvent.click(screen.getByTestId('track_promptness'));
        expect(setFieldValue).toHaveBeenCalledTimes(1);
        expect(setFieldValue).toHaveBeenCalledWith('track_promptness', true);
    });

    it('disables the switch when the form has no period type', () => {
        renderDeadline(
            makeValues({ period_type: undefined, track_promptness: false }),
            { hasPeriod: false },
        );
        expect(screen.getByTestId('track_promptness')).toBeDisabled();
    });

    it('shows the deadlines of the last three periods', () => {
        renderDeadline(makeValues());
        expect(
            screen.getByTestId('input-field-promptness_grace_period_days'),
        ).toHaveValue('10');
        expect(screen.getByTestId('deadline-example')).toHaveTextContent(
            `A submission for August 2026 is on time until ${date('2026-09-10')} and late from ${date('2026-09-11')}.`,
        );
        const rows = screen.getAllByTestId('deadline-row');
        expect(rows).toHaveLength(3);
        const cells = within(rows[0]).getAllByRole('cell');
        expect(cells.map(cell => cell.textContent)).toEqual([
            'August 2026',
            date('2026-08-31'),
            date('2026-09-10'),
            date('2026-09-11'),
        ]);
        expect(within(rows[2]).getByText('June 2026')).toBeInTheDocument();
        expect(
            screen.getByText(
                'On time — received within 10 days of the period end',
            ),
        ).toBeInTheDocument();
    });

    it('shows the deadlines with 0 days while the days are empty', () => {
        renderDeadline(makeValues({ promptness_grace_period_days: null }));
        expect(
            screen.getByTestId('input-field-promptness_grace_period_days'),
        ).toHaveValue('');
        expect(screen.getByTestId('deadline-example')).toHaveTextContent(
            `A submission for August 2026 is on time until ${date('2026-08-31')} and late from ${date('2026-09-01')}.`,
        );
        const cells = within(
            screen.getAllByTestId('deadline-row')[0],
        ).getAllByRole('cell');
        expect(cells.map(cell => cell.textContent)).toEqual([
            'August 2026',
            date('2026-08-31'),
            date('2026-08-31'),
            date('2026-09-01'),
        ]);
        expect(
            screen.getByText(
                'On time — received within 0 days of the period end',
            ),
        ).toBeInTheDocument();
    });

    it('sets the days as null when the input is emptied', () => {
        const setFieldValue = renderDeadline(makeValues());
        fireEvent.change(
            screen.getByTestId('input-field-promptness_grace_period_days'),
            { target: { value: '' } },
        );
        expect(setFieldValue).toHaveBeenCalledWith(
            'promptness_grace_period_days',
            null,
        );
    });

    it('links to the promptness page of the current period of the saved form', () => {
        renderDeadline(makeValues({ period_type: 'QUARTER' }), {
            formId: 5,
            savedPromptnessPeriodType: PERIOD_TYPE_MONTH,
        });
        const link = screen.getByText('View promptness').closest('a');
        expect(link?.getAttribute('href')).toContain('formId/5');
        expect(link?.getAttribute('href')).toContain('period/202609');
    });

    it('has no promptness link for a new form', () => {
        renderDeadline(makeValues(), {
            savedPromptnessPeriodType: PERIOD_TYPE_MONTH,
        });
        expect(screen.queryByText('View promptness')).not.toBeInTheDocument();
    });

    it('has no promptness link until the promptness settings are saved', () => {
        renderDeadline(makeValues(), { formId: 5 });
        expect(screen.queryByText('View promptness')).not.toBeInTheDocument();
    });
});

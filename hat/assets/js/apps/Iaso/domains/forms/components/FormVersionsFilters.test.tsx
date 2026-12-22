import React from 'react';
import { AdapterMoment } from '@mui/x-date-pickers/AdapterMoment';
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { FormVersionsFilters } from './FormVersionsFilters';

const mockRedirectTo = vi.fn();

vi.mock('bluesquare-components', async importOriginal => {
    const actual =
        await importOriginal<typeof import('bluesquare-components')>();
    return {
        ...actual,
        useRedirectTo: () => mockRedirectTo,
    };
});

vi.mock('Iaso/domains/users/hooks/useGetProfilesDropdown', () => ({
    useGetProfilesDropdown: () => ({
        data: [
            { value: 3, label: 'cgerard' },
            { value: 7, label: 'a.dupont' },
        ],
    }),
}));

vi.mock('Iaso/components/filters/UserAsyncSelect', () => ({
    UserAsyncSelect: () => <div data-testid="user-async-select" />,
}));

const BASE_URL = 'forms/detail';

const renderFilters = (params = {}) =>
    renderWithThemeAndIntlProvider(
        <LocalizationProvider dateAdapter={AdapterMoment}>
            <MemoryRouter>
                <FormVersionsFilters
                    baseUrl={BASE_URL}
                    params={{ formId: '12', tab: 'versions', ...params }}
                />
            </MemoryRouter>
        </LocalizationProvider>,
    );

describe('FormVersionsFilters', () => {
    beforeEach(() => {
        mockRedirectTo.mockClear();
    });

    it('shows no active filter by default', () => {
        renderFilters();
        expect(screen.getByText('No active filter')).toBeInTheDocument();
    });

    it('opens the drawer with the created by and created in filters', async () => {
        renderFilters();
        await userEvent.click(screen.getByText('No active filter'));
        await waitFor(() => {
            expect(screen.getByTestId('user-async-select')).toBeVisible();
        });
        expect(screen.getAllByLabelText('Created in')[0]).toBeVisible();
    });

    it('shows the active filters as chips, with the user names', async () => {
        renderFilters({
            versionsCreatedBy: '3,7',
            versionsCreatedIn: '15-01-2025',
        });
        await waitFor(() => {
            expect(screen.getByText(/cgerard/)).toBeInTheDocument();
        });
        expect(
            screen.getByText('Created by: cgerard, a.dupont'),
        ).toBeInTheDocument();
        expect(screen.getByText('Created in: 15/01/2025')).toBeInTheDocument();
    });

    it('clears every filter and keeps the other params', async () => {
        renderFilters({
            versionsCreatedBy: '3',
            versionsCreatedIn: '15-01-2025',
        });
        await userEvent.click(screen.getByRole('button', { name: /clear/i }));
        expect(mockRedirectTo).toHaveBeenCalledWith(BASE_URL, {
            formId: '12',
            tab: 'versions',
            page: '1',
            versionsCreatedBy: undefined,
            versionsCreatedIn: undefined,
        });
    });
});

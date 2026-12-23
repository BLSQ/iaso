import React from 'react';
import { AdapterMoment } from '@mui/x-date-pickers/AdapterMoment';
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { baseUrls } from '../../../../constants/urls';
import { FormParams } from '../../types/forms';
import { FormAttachmentsFilters } from './FormAttachmentsFilters';

const mockRedirectTo = vi.fn();

vi.mock('bluesquare-components', async importOriginal => ({
    ...(await importOriginal<typeof import('bluesquare-components')>()),
    useRedirectTo: () => mockRedirectTo,
}));

const renderFilters = (params: Partial<FormParams> = {}) =>
    renderWithThemeAndIntlProvider(
        <LocalizationProvider dateAdapter={AdapterMoment}>
            <MemoryRouter>
                <FormAttachmentsFilters
                    params={{ formId: '12', tab: 'attachments', ...params }}
                />
            </MemoryRouter>
        </LocalizationProvider>,
    );

describe('FormAttachmentsFilters', () => {
    beforeEach(() => {
        mockRedirectTo.mockClear();
    });

    it('shows no active filter by default', () => {
        renderFilters();
        expect(screen.getByText('No active filter')).toBeInTheDocument();
    });

    it('opens the drawer with the search and created in filters only', async () => {
        renderFilters();
        await userEvent.click(screen.getByText('No active filter'));
        await waitFor(() => {
            expect(screen.getAllByLabelText('Search')[0]).toBeVisible();
        });
        expect(screen.getAllByLabelText('Created in')[0]).toBeVisible();
        expect(screen.queryByLabelText('File type')).not.toBeInTheDocument();
    });

    it('shows the active search and date as chips, not the file type', () => {
        renderFilters({
            search: 'logo',
            fileType: 'image',
            createdIn: '15-01-2025',
        });
        expect(screen.getByText('Search: logo')).toBeInTheDocument();
        expect(screen.queryByText(/File type/)).not.toBeInTheDocument();
        expect(screen.getByText('Created in: 15/01/2025')).toBeInTheDocument();
    });

    it('clears the filters, goes back to the first page and keeps the file type and the other params', async () => {
        renderFilters({
            search: 'logo',
            fileType: 'video',
            createdIn: '15-01-2025',
            attachmentsPage: '3',
            attachmentsOrder: 'name',
        });
        await userEvent.click(screen.getByRole('button', { name: /clear/i }));
        expect(mockRedirectTo).toHaveBeenCalledWith(baseUrls.formDetail, {
            formId: '12',
            tab: 'attachments',
            attachmentsOrder: 'name',
            attachmentsPage: '1',
            fileType: 'video',
            search: undefined,
            createdIn: undefined,
        });
    });
});

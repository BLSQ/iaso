import React from 'react';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { baseUrls } from '../../../constants/urls';
import { ProjectsFilters } from './ProjectsFilters';

const mockRedirectTo = vi.fn();

vi.mock('bluesquare-components', async importOriginal => {
    const actual =
        await importOriginal<typeof import('bluesquare-components')>();
    return {
        ...actual,
        useRedirectTo: () => mockRedirectTo,
    };
});

const renderFilters = (params = {}) =>
    renderWithThemeAndIntlProvider(
        <MemoryRouter>
            <ProjectsFilters
                params={{
                    accountId: '1',
                    pageSize: '20',
                    order: 'name',
                    page: '3',
                    search: 'belgium',
                    ...params,
                }}
            />
        </MemoryRouter>,
    );

const applySearch = async (text: string) => {
    const user = userEvent.setup();
    await user.click(screen.getByText('Active filters'));
    const searchInput = await screen.findByDisplayValue('belgium');
    await user.clear(searchInput);
    if (text) {
        await user.type(searchInput, text);
    }
    await user.click(screen.getByRole('button', { name: /apply/i }));
};

describe('ProjectsFilters', () => {
    beforeEach(() => {
        mockRedirectTo.mockClear();
    });

    it('shows the search of the URL as an active filter', async () => {
        renderFilters();
        await waitFor(() => {
            expect(screen.getByText('Search: belgium')).toBeInTheDocument();
        });
    });

    it('puts the search in the URL, back on page 1, other params kept', async () => {
        renderFilters();
        await applySearch('france');
        await waitFor(() => {
            expect(mockRedirectTo).toHaveBeenCalledWith(baseUrls.projects, {
                accountId: '1',
                pageSize: '20',
                order: 'name',
                page: '1',
                search: 'france',
            });
        });
    });

    it('removes the search from the URL when it is cleared', async () => {
        renderFilters();
        await applySearch('');
        await waitFor(() => {
            expect(mockRedirectTo).toHaveBeenCalledWith(baseUrls.projects, {
                accountId: '1',
                pageSize: '20',
                order: 'name',
                page: '1',
                search: undefined,
            });
        });
    });
});

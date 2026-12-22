import React from 'react';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { FormVersionActions } from './FormVersionActions';

const mockDialog = vi.fn();

vi.mock('./FormVersionsDialogComponent', () => ({
    default: (props: Record<string, any>) => {
        mockDialog(props);
        return <div data-testid="form-version-dialog" />;
    },
}));

const XLS_FILE = '/media/forms/form_2025060601.xlsx';

const makeVersion = (overrides = {}) => ({
    id: 4,
    version_id: '2025060601',
    start_period: null,
    end_period: null,
    xls_file: XLS_FILE,
    ...overrides,
});

const renderActions = (formVersion = makeVersion()) =>
    renderWithThemeAndIntlProvider(
        <FormVersionActions
            formVersion={formVersion}
            formId={12}
            periodType="MONTH"
        />,
    );

describe('FormVersionActions', () => {
    it('opens the edit dialog of the version from the gear', async () => {
        renderActions();
        expect(
            screen.queryByTestId('form-version-dialog'),
        ).not.toBeInTheDocument();

        await userEvent.click(screen.getByRole('button', { name: 'Edit' }));

        expect(screen.getByTestId('form-version-dialog')).toBeInTheDocument();
        expect(mockDialog).toHaveBeenLastCalledWith(
            expect.objectContaining({
                defaultOpen: true,
                formId: 12,
                periodType: 'MONTH',
                formVersion: expect.objectContaining({ id: 4 }),
            }),
        );
    });

    it('downloads the XLSForm file from the more actions menu', async () => {
        renderActions();
        await userEvent.click(
            screen.getByRole('button', { name: 'More actions' }),
        );
        const download = screen.getByRole('menuitem', {
            name: 'Download XLSForm',
        });
        expect(download).toHaveAttribute('href', XLS_FILE);
        expect(download).toHaveAttribute('download');
    });

    it('has no more actions menu when the version has no XLSForm file', () => {
        renderActions(makeVersion({ xls_file: null }));
        expect(screen.getByRole('button', { name: 'Edit' })).toBeVisible();
        expect(
            screen.queryByRole('button', { name: 'More actions' }),
        ).not.toBeInTheDocument();
    });
});

import React from 'react';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { FormPredefinedFilter } from '../types/forms';
import { PredefinedFilterActions } from './PredefinedFilterActions';

const mockEditModal = vi.fn();

vi.mock('./PredefinedFilterModal', () => ({
    NoTrigger: () => null,
    EditPredefinedFilterModal: (props: Record<string, any>) => {
        mockEditModal(props);
        return <div data-testid="edit-predefined-filter-modal" />;
    },
}));

const predefinedFilter: FormPredefinedFilter = {
    id: 7,
    form_id: 12,
    name: 'Under 2 with fever',
    short_name: 'U2 fever',
    json_logic: { '<': [{ var: 'age_months' }, 24] },
    created_at: 1759395000,
    updated_at: 1759912800,
};

const renderActions = (onDelete = vi.fn()) => {
    renderWithThemeAndIntlProvider(
        <PredefinedFilterActions
            predefinedFilter={predefinedFilter}
            formId={12}
            save={vi.fn()}
            isSaving={false}
            onDelete={onDelete}
        />,
    );
    return { onDelete };
};

const openDeleteDialog = async () => {
    await userEvent.click(screen.getByRole('button', { name: 'More actions' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Delete' }));
};

describe('PredefinedFilterActions', () => {
    it('opens the edit dialog of the filter from the gear', async () => {
        renderActions();
        expect(
            screen.queryByTestId('edit-predefined-filter-modal'),
        ).not.toBeInTheDocument();

        await userEvent.click(screen.getByRole('button', { name: 'Edit' }));

        expect(
            screen.getByTestId('edit-predefined-filter-modal'),
        ).toBeInTheDocument();
        expect(mockEditModal).toHaveBeenLastCalledWith(
            expect.objectContaining({
                defaultOpen: true,
                form_id: 12,
                id: 7,
                predefinedFilter,
            }),
        );
    });

    it('deletes the filter once the deletion is confirmed', async () => {
        const { onDelete } = renderActions();
        await openDeleteDialog();

        await userEvent.click(screen.getByRole('button', { name: 'Yes' }));

        expect(onDelete).toHaveBeenCalledWith(7);
    });

    it('keeps the filter when the deletion is cancelled', async () => {
        const { onDelete } = renderActions();
        await openDeleteDialog();

        await userEvent.click(screen.getByRole('button', { name: 'No' }));

        expect(onDelete).not.toHaveBeenCalled();
    });

    it('opens the delete dialog again after it was closed', async () => {
        renderActions();
        await openDeleteDialog();
        await userEvent.click(screen.getByRole('button', { name: 'No' }));
        await waitFor(() =>
            expect(
                screen.queryByRole('button', { name: 'Yes' }),
            ).not.toBeInTheDocument(),
        );

        await openDeleteDialog();

        expect(screen.getByRole('button', { name: 'Yes' })).toBeVisible();
    });
});

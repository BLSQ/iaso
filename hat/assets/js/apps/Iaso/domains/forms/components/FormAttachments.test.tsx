import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { FormAttachment, FormParams } from '../types/forms';
import { FormAttachments } from './FormAttachments';

const mockRedirectToReplace = vi.fn();
const mockUseGetAttachments = vi.fn();

vi.mock('bluesquare-components', async importOriginal => ({
    ...(await importOriginal<typeof import('bluesquare-components')>()),
    useRedirectToReplace: () => mockRedirectToReplace,
}));

vi.mock('../hooks/useGetAttachments', () => ({
    useGetAttachments: (params: FormParams) => mockUseGetAttachments(params),
}));

vi.mock('../hooks/useUploadAttachment', () => ({
    useUploadAttachment: () => ({ mutateAsync: vi.fn(), isLoading: false }),
}));

vi.mock('../hooks/useDeleteAttachment', () => ({
    useDeleteAttachment: () => ({ mutateAsync: vi.fn() }),
}));

vi.mock('./attachments/FileTypeTiles', () => ({
    FileTypeTiles: () => <div>File type tiles</div>,
}));

vi.mock('./attachments/FormAttachmentsFilters', () => ({
    FormAttachmentsFilters: () => <div>Attachments filters</div>,
}));

vi.mock('./AttachmentModal', () => ({
    AttachmentModal: () => <button type="button">Upload file</button>,
}));

const makeAttachment = (id: number, name: string): FormAttachment => ({
    id,
    name,
    file: `https://files.test/${name}`,
    file_size: 2048,
    md5: 'md5',
    form_id: 3,
    created_at: 1791976680,
    updated_at: 1791976680,
});

const baseParams: FormParams = { formId: '3', tab: 'attachments' };

const renderAttachments = (params: FormParams = baseParams) =>
    renderWithThemeAndIntlProvider(
        <MemoryRouter>
            <FormAttachments params={params} />
        </MemoryRouter>,
    );

describe('FormAttachments', () => {
    beforeEach(() => {
        mockRedirectToReplace.mockClear();
        mockUseGetAttachments.mockReturnValue({
            data: {
                count: 2,
                pages: 1,
                results: [
                    makeAttachment(1, 'ministry_logo.png'),
                    makeAttachment(2, 'oedema_check.jpg'),
                ],
            },
            isFetching: false,
        });
    });

    it('shows one card per attachment with the total count', () => {
        renderAttachments();
        expect(screen.getByText('ministry_logo.png')).toBeInTheDocument();
        expect(screen.getByText('oedema_check.jpg')).toBeInTheDocument();
        expect(screen.getAllByText('2 KB')).toHaveLength(2);
        expect(screen.getByText(/^2 result/)).toBeInTheDocument();
        expect(screen.getByText('File type tiles')).toBeInTheDocument();
        expect(screen.getByText('Attachments filters')).toBeInTheDocument();
        expect(screen.getByText('Upload file')).toBeInTheDocument();
    });

    it('shows an empty message without attachments', () => {
        mockUseGetAttachments.mockReturnValue({
            data: { count: 0, pages: 0, results: [] },
            isFetching: false,
        });
        renderAttachments();
        expect(screen.getByText('No attachments')).toBeInTheDocument();
    });

    it('hides the sort control without attachments', () => {
        mockUseGetAttachments.mockReturnValue({
            data: { count: 0, pages: 0, results: [] },
            isFetching: false,
        });
        renderAttachments();
        expect(screen.queryByText('Sort by')).not.toBeInTheDocument();
        expect(
            screen.queryByRole('button', { name: 'Sort by date' }),
        ).not.toBeInTheDocument();
    });

    it('keeps room for the spinner while the first page loads', () => {
        mockUseGetAttachments.mockReturnValue({
            data: undefined,
            isFetching: true,
        });
        renderAttachments();
        expect(screen.getByText('No attachments')).not.toBeVisible();
    });

    it('hides the sort control while the first page loads', () => {
        mockUseGetAttachments.mockReturnValue({
            data: undefined,
            isFetching: true,
        });
        renderAttachments();
        expect(
            screen.queryByRole('button', { name: 'Sort by date' }),
        ).not.toBeInTheDocument();
    });

    it('sorts by newest upload first by default', () => {
        renderAttachments();
        expect(
            screen.getByRole('button', { name: 'Sort by date' }),
        ).toHaveAttribute('aria-pressed', 'true');
        expect(
            screen.getByRole('button', { name: 'Descending order' }),
        ).toBeInTheDocument();
    });

    it('goes back to the first page when the sort changes', () => {
        renderAttachments({ ...baseParams, attachmentsPage: '3' });
        fireEvent.click(screen.getByRole('button', { name: 'Sort by name' }));
        expect(mockRedirectToReplace).toHaveBeenCalledWith(
            expect.any(String),
            expect.objectContaining({
                attachmentsOrder: '-name',
                attachmentsPage: '1',
            }),
        );
    });

    it('changes page with the pagination', () => {
        mockUseGetAttachments.mockReturnValue({
            data: {
                count: 45,
                pages: 3,
                results: [makeAttachment(1, 'ministry_logo.png')],
            },
            isFetching: false,
        });
        renderAttachments();
        fireEvent.click(screen.getByRole('button', { name: 'Next' }));
        expect(mockRedirectToReplace).toHaveBeenCalledWith(
            expect.any(String),
            expect.objectContaining({ attachmentsPage: '2' }),
        );
    });
});

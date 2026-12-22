import React from 'react';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { baseUrls } from '../../../../constants/urls';
import { FormParams } from '../../types/forms';
import { FileTypeTiles } from './FileTypeTiles';

const mockRedirectTo = vi.fn();
const mockUseGetAttachmentsCounts = vi.fn();

vi.mock('bluesquare-components', async importOriginal => ({
    ...(await importOriginal<typeof import('bluesquare-components')>()),
    useRedirectTo: () => mockRedirectTo,
}));

vi.mock('../../hooks/useGetAttachments', () => ({
    useGetAttachmentsCounts: (params: FormParams) =>
        mockUseGetAttachmentsCounts(params),
}));

const baseParams: FormParams = { formId: '12', tab: 'attachments' };

const renderTiles = (params: Partial<FormParams> = {}) =>
    renderWithThemeAndIntlProvider(
        <FileTypeTiles params={{ ...baseParams, ...params }} />,
    );

describe('FileTypeTiles', () => {
    beforeEach(() => {
        mockRedirectTo.mockClear();
        mockUseGetAttachmentsCounts.mockReturnValue({
            data: { all: 12, image: 4, document: 4, audio: 2, video: 2 },
            isLoading: false,
        });
    });

    it('shows the count of each file type', () => {
        renderTiles();
        expect(screen.getByText('File type')).toBeInTheDocument();
        expect(screen.getByTestId('file-type-tile-all')).toHaveTextContent(
            'All files12',
        );
        expect(screen.getByTestId('file-type-tile-image')).toHaveTextContent(
            'Images4',
        );
        expect(screen.getByTestId('file-type-tile-document')).toHaveTextContent(
            'Documents4',
        );
        expect(screen.getByTestId('file-type-tile-audio')).toHaveTextContent(
            'Audio2',
        );
        expect(screen.getByTestId('file-type-tile-video')).toHaveTextContent(
            'Videos2',
        );
    });

    it('fills each bar with the share of all files', () => {
        renderTiles();
        expect(screen.getByTestId('file-type-tile-all-share')).toHaveStyle({
            width: '100%',
        });
        expect(screen.getByTestId('file-type-tile-image-share')).toHaveStyle({
            width: '33%',
        });
        expect(screen.getByTestId('file-type-tile-audio-share')).toHaveStyle({
            width: '17%',
        });
    });

    it('has empty bars without files', () => {
        mockUseGetAttachmentsCounts.mockReturnValue({
            data: { all: 0, image: 0, document: 0, audio: 0, video: 0 },
            isLoading: false,
        });
        renderTiles();
        expect(screen.getByTestId('file-type-tile-image-share')).toHaveStyle({
            width: '0%',
        });
    });

    it('selects "All files" without file type and the file type otherwise', () => {
        renderTiles({ fileType: 'audio' });
        expect(screen.getByTestId('file-type-tile-audio')).toHaveAttribute(
            'aria-selected',
            'true',
        );
        expect(screen.getByTestId('file-type-tile-all')).toHaveAttribute(
            'aria-selected',
            'false',
        );
    });

    it('filters on the clicked file type from the first page', async () => {
        renderTiles({ attachmentsPage: '3' });
        await userEvent.click(screen.getByTestId('file-type-tile-image'));
        expect(mockRedirectTo).toHaveBeenCalledWith(baseUrls.formDetail, {
            ...baseParams,
            attachmentsPage: '1',
            fileType: 'image',
        });
    });

    it('removes the file type filter with "All files"', async () => {
        renderTiles({ fileType: 'video' });
        await userEvent.click(screen.getByTestId('file-type-tile-all'));
        expect(mockRedirectTo).toHaveBeenCalledWith(baseUrls.formDetail, {
            ...baseParams,
            attachmentsPage: '1',
            fileType: undefined,
        });
    });
});

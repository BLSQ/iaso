import React from 'react';
import AudiotrackIcon from '@mui/icons-material/Audiotrack';
import DescriptionIcon from '@mui/icons-material/Description';
import ImageIcon from '@mui/icons-material/Image';
import InsertDriveFileIcon from '@mui/icons-material/InsertDriveFile';
import MovieIcon from '@mui/icons-material/Movie';
import PictureAsPdfIcon from '@mui/icons-material/PictureAsPdf';
import { fireEvent, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { DateTimeCell } from '../../../../components/Cells/DateTimeCell';
import { FormAttachment } from '../../types/forms';
import { AttachmentCard, getAttachmentIcon } from './AttachmentCard';

const attachment: FormAttachment = {
    id: 12,
    name: 'danger_signs_chart.png',
    file: 'https://files.test/danger_signs_chart.png',
    file_size: 412 * 1024,
    md5: 'abc',
    form_id: 3,
    created_at: 1791976680,
    updated_at: 1791976680,
};

const renderCard = (props: Partial<FormAttachment> = {}) => {
    const onDelete = vi.fn();
    renderWithThemeAndIntlProvider(
        <MemoryRouter>
            <AttachmentCard
                attachment={{ ...attachment, ...props }}
                onDelete={onDelete}
            />
        </MemoryRouter>,
    );
    return onDelete;
};

describe('getAttachmentIcon', () => {
    it.each([
        ['photo.PNG', ImageIcon],
        ['clip.mp4', MovieIcon],
        ['report.pdf', PictureAsPdfIcon],
        ['list.csv', DescriptionIcon],
        ['jingle.mp3', AudiotrackIcon],
        ['data.xml', InsertDriveFileIcon],
        ['no_extension', InsertDriveFileIcon],
    ])('picks the icon of %s', (name, icon) => {
        expect(getAttachmentIcon(name)).toBe(icon);
    });
});

describe('AttachmentCard', () => {
    it('shows the name, the last upload date and the size', () => {
        renderCard();
        expect(screen.getByText('danger_signs_chart.png')).toBeInTheDocument();
        expect(
            screen.getByText(DateTimeCell({ value: attachment.updated_at })),
        ).toBeInTheDocument();
        expect(screen.getByText('412 KB')).toBeInTheDocument();
    });

    it('shows no size when it is unknown', () => {
        renderCard({ file_size: null });
        expect(screen.queryByText(/KB$/)).not.toBeInTheDocument();
    });

    it('links the download button to the file', () => {
        renderCard();
        const link = screen.getByRole('link');
        expect(link).toHaveAttribute(
            'href',
            'https://files.test/danger_signs_chart.png',
        );
        expect(link).toHaveAttribute('download');
    });

    it('deletes the attachment after confirmation', () => {
        const onDelete = renderCard();
        const deleteButton = document.querySelector(
            '[data-test="delete-dialog-button-attachment-12"]',
        ) as HTMLElement;
        fireEvent.click(deleteButton);
        const dialog = screen.getByRole('dialog');
        fireEvent.click(within(dialog).getByRole('button', { name: 'Yes' }));
        expect(onDelete).toHaveBeenCalledWith(12);
    });
});

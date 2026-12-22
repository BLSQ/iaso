import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import {
    AttachmentsSortControl,
    parseAttachmentsOrder,
} from './AttachmentsSortControl';

const renderControl = (order: string) => {
    const onChange = vi.fn();
    renderWithThemeAndIntlProvider(
        <AttachmentsSortControl order={order} onChange={onChange} />,
    );
    return onChange;
};

describe('parseAttachmentsOrder', () => {
    it.each([
        ['-updated_at', { field: 'date', desc: true }],
        ['updated_at', { field: 'date', desc: false }],
        ['name', { field: 'name', desc: false }],
        ['-name', { field: 'name', desc: true }],
    ])('reads %s', (order, expected) => {
        expect(parseAttachmentsOrder(order)).toEqual(expected);
    });
});

describe('AttachmentsSortControl', () => {
    it('shows the active sort field and direction', () => {
        renderControl('-updated_at');
        expect(screen.getByText('Sort by')).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Sort by date' }),
        ).toHaveAttribute('aria-pressed', 'true');
        expect(
            screen.getByRole('button', { name: 'Sort by name' }),
        ).toHaveAttribute('aria-pressed', 'false');
        expect(
            screen.getByRole('button', { name: 'Descending order' }),
        ).toBeInTheDocument();
    });

    it.each([
        ['-updated_at', 'Sort by name', '-name'],
        ['updated_at', 'Sort by name', 'name'],
        ['name', 'Sort by date', 'updated_at'],
        ['-name', 'Sort by date', '-updated_at'],
    ])(
        'keeps the direction when switching field (%s, %s)',
        (order, button, expected) => {
            const onChange = renderControl(order);
            fireEvent.click(screen.getByRole('button', { name: button }));
            expect(onChange).toHaveBeenCalledWith(expected);
        },
    );

    it('does nothing when clicking the active field', () => {
        const onChange = renderControl('name');
        fireEvent.click(screen.getByRole('button', { name: 'Sort by name' }));
        expect(onChange).not.toHaveBeenCalled();
    });

    it('flips the direction and keeps the field', () => {
        const onChange = renderControl('name');
        fireEvent.click(
            screen.getByRole('button', { name: 'Ascending order' }),
        );
        expect(onChange).toHaveBeenCalledWith('-name');
    });
});

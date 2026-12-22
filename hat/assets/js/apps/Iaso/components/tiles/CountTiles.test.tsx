import React from 'react';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../tests/helpers';
import { CountTile, CountTiles } from './CountTiles';

type Key = 'all' | 'images';

const tiles: CountTile<Key>[] = [
    { key: 'all', label: 'All files', count: 12, share: 1 },
    { key: 'images', label: 'Images', count: 4, share: 4 / 12 },
];

type Overrides = {
    tiles?: CountTile<Key>[];
    selectedKey?: Key;
    isLoading?: boolean;
    tileWidth?: number;
};

const renderTiles = (props: Overrides = {}) => {
    const onChange = vi.fn();
    renderWithThemeAndIntlProvider(
        <CountTiles<Key>
            title="File type"
            testIdPrefix="tile"
            tiles={tiles}
            selectedKey="all"
            onChange={onChange}
            {...props}
        />,
    );
    return onChange;
};

describe('CountTiles', () => {
    it('shows the title and each tile with its count', () => {
        renderTiles();
        expect(screen.getByText('File type')).toBeInTheDocument();
        expect(screen.getByTestId('tile-all')).toHaveTextContent('All files12');
        expect(screen.getByTestId('tile-images')).toHaveTextContent('Images4');
    });

    it('marks the selected tile', () => {
        renderTiles({ selectedKey: 'images' });
        expect(screen.getByTestId('tile-images')).toHaveAttribute(
            'aria-selected',
            'true',
        );
        expect(screen.getByTestId('tile-all')).toHaveAttribute(
            'aria-selected',
            'false',
        );
    });

    it('fills the share bar with the share of the tile', () => {
        renderTiles();
        expect(screen.getByTestId('tile-all-share')).toHaveStyle({
            width: '100%',
        });
        expect(screen.getByTestId('tile-images-share')).toHaveStyle({
            width: '33%',
        });
    });

    it('has no share bar without share', () => {
        renderTiles({ tiles: [{ key: 'all', label: 'All', count: 1 }] });
        expect(screen.queryByTestId('tile-all-share')).not.toBeInTheDocument();
    });

    it('shows a placeholder instead of the counts while loading', () => {
        renderTiles({ isLoading: true });
        expect(screen.getByTestId('tile-all')).toHaveTextContent('All files');
        expect(screen.getByTestId('tile-all')).not.toHaveTextContent('12');
    });

    it('starts the tiles at 160px wide by default', () => {
        renderTiles();
        expect(screen.getByTestId('tile-all')).toHaveStyle({
            flex: '1 1 160px',
        });
    });

    it('starts the tiles at the given width', () => {
        renderTiles({ tileWidth: 120 });
        expect(screen.getByTestId('tile-all')).toHaveStyle({
            flex: '1 1 120px',
        });
    });

    it('calls onChange with the clicked tile', async () => {
        const onChange = renderTiles();
        await userEvent.click(screen.getByTestId('tile-images'));
        expect(onChange).toHaveBeenCalledWith('images');
    });
});

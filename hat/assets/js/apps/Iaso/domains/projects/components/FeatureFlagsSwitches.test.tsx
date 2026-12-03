import React from 'react';
import { fireEvent, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { FeatureFlag, ProjectFeatureFlag } from '../types/featureFlag';
import { FeatureFlagsSwitches } from './FeatureFlagsSwitches';

const featureFlag = (
    id: number,
    code: string,
    name: string,
    category: string,
): FeatureFlag => ({
    id,
    code,
    name,
    category,
    description: '',
    configuration_schema: null as unknown as Record<string, any>,
    is_dangerous: false,
});

const zipSync = featureFlag(
    1,
    'MOBILE_SYNCHRONIZE_WITH_ZIP',
    'Sync with ZIP files',
    'DCO',
);
const takePicture = featureFlag(2, 'TAKE_GPS_ON_FORM', 'Take GPS', 'DCO');
const forbidOutOfBounds = featureFlag(
    3,
    'FORBID_OUT_OF_BOUNDS',
    'Forbid out of bounds',
    'GEO',
);
const featureFlags = [zipSync, takePicture, forbidOutOfBounds];

const renderSwitches = (
    projectFeatureFlags: ProjectFeatureFlag[] = [],
    onFeatureFlagsChanged = vi.fn(),
) =>
    renderWithThemeAndIntlProvider(
        <FeatureFlagsSwitches
            featureFlags={featureFlags}
            projectFeatureFlags={projectFeatureFlags}
            onFeatureFlagsChanged={onFeatureFlagsChanged}
            isLoading={false}
        />,
    );

const visibleRows = (): string[] =>
    screen
        .getAllByRole('row')
        .slice(1) // header
        .map(row => row.textContent ?? '');

const typeSearch = (text: string) =>
    fireEvent.change(screen.getByRole('textbox', { name: /search/i }), {
        target: { value: text },
    });

describe('FeatureFlagsSwitches search', () => {
    it('lists only the collapsed categories without search', () => {
        renderSwitches();
        expect(visibleRows()).toEqual([
            'Data collection options',
            'Geographic options',
        ]);
    });

    it('opens the category of the flags matching the search, case-insensitively', () => {
        renderSwitches();
        typeSearch('zip');
        expect(visibleRows()).toEqual([
            'Data collection options',
            zipSync.name,
        ]);
    });

    it('matches the flag code and the category label', () => {
        renderSwitches();
        typeSearch('out_of_bounds');
        expect(visibleRows()).toEqual([
            'Geographic options',
            forbidOutOfBounds.name,
        ]);

        typeSearch('data collection');
        expect(visibleRows()).toEqual([
            'Data collection options',
            zipSync.name,
            takePicture.name,
        ]);
    });

    it('shows no flag when nothing matches', () => {
        renderSwitches();
        typeSearch('nothing like this');
        expect(screen.queryByText('Data collection options')).toBeNull();
        expect(screen.queryByText('Geographic options')).toBeNull();
        expect(screen.getByText('No result found')).toBeInTheDocument();
    });

    it('shows no "No result" message while the flags are loading', () => {
        renderWithThemeAndIntlProvider(
            <FeatureFlagsSwitches
                featureFlags={[]}
                projectFeatureFlags={[]}
                onFeatureFlagsChanged={vi.fn()}
                isLoading
            />,
        );
        expect(screen.queryByText('No result found')).toBeNull();
    });

    it('goes back to the collapsed categories when the search is cleared', () => {
        renderSwitches();
        typeSearch('zip');
        // the clear button of SearchInput has no accessible name, only its icon
        fireEvent.click(
            screen.getByTestId('ClearIcon').closest('button') as HTMLElement,
        );
        expect(visibleRows()).toEqual([
            'Data collection options',
            'Geographic options',
        ]);
    });

    it('closes a category by hand while searching, without changing the categories opened without search', () => {
        renderSwitches();
        typeSearch('zip');
        const toggleOf = (groupLabel: string) =>
            within(
                screen
                    .getAllByRole('row')
                    .find(row => row.textContent === groupLabel) as HTMLElement,
            ).getByRole('button');
        fireEvent.click(toggleOf('Data collection options'));
        expect(visibleRows()).toEqual(['Data collection options']);

        typeSearch('zi');
        expect(visibleRows()).toEqual([
            'Data collection options',
            zipSync.name,
        ]);

        fireEvent.click(toggleOf('Data collection options'));
        typeSearch('');
        expect(visibleRows()).toEqual([
            'Data collection options',
            'Geographic options',
        ]);
    });

    it('keeps the flags hidden by the search when one is switched on', () => {
        const onFeatureFlagsChanged = vi.fn();
        renderSwitches([forbidOutOfBounds], onFeatureFlagsChanged);
        typeSearch('zip');
        const zipRow = screen
            .getAllByRole('row')
            .find(row => row.textContent === zipSync.name) as HTMLElement;
        fireEvent.click(within(zipRow).getByRole('checkbox'));
        expect(onFeatureFlagsChanged).toHaveBeenCalledWith([
            forbidOutOfBounds,
            expect.objectContaining({ code: zipSync.code }),
        ]);
    });
});

import { createElement, ReactNode } from 'react';
import { Theme, ThemeProvider } from '@mui/material/styles';
import { renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { OrgUnit } from '../../types/orgUnit';
import {
    getBreadcrumbs,
    useGetValidationStatusColor,
    useOrgUnitBreadCrumbs,
} from './utils';

// Distinct sentinel values, so a status mapped to the wrong
// palette entry (e.g. error instead of warning) fails the test.
const theme = {
    palette: {
        warning: { main: 'warning-main' },
        success: { main: 'success-main' },
        error: { main: 'error-main' },
        text: { primary: 'text-primary' },
    },
} as unknown as Theme;

const themeWrapper = ({ children }: { children: ReactNode }) =>
    createElement(ThemeProvider, { theme }, children);

const belgium = {
    id: 1,
    name: 'Belgium',
} as OrgUnit;

const hainaut = {
    id: 2,
    name: 'Hainaut',
    parent: belgium,
} as OrgUnit;

const mons = {
    id: 3,
    name: 'Mons',
    parent: hainaut,
} as OrgUnit;

describe('getBreadcrumbs', () => {
    it('returns an empty list when there is no org unit', () => {
        expect(getBreadcrumbs({})).toEqual([]);
    });

    it('returns the org unit when it has no parent', () => {
        expect(getBreadcrumbs({ orgUnit: belgium })).toEqual([belgium]);
    });

    it('walks from the org unit up to the root', () => {
        expect(getBreadcrumbs({ orgUnit: mons })).toEqual([
            mons,
            hainaut,
            belgium,
        ]);
    });
});

describe('useOrgUnitBreadCrumbs', () => {
    it('returns the path from the root down to the org unit', () => {
        const { result } = renderHook(() =>
            useOrgUnitBreadCrumbs({ orgUnit: mons }),
        );

        expect(result.current.map(orgUnit => orgUnit.name)).toEqual([
            'Belgium',
            'Hainaut',
            'Mons',
        ]);
    });
});

describe('useGetValidationStatusColor', () => {
    it('returns a function mapping statuses to the theme colors', () => {
        const { result } = renderHook(() => useGetValidationStatusColor(), {
            wrapper: themeWrapper,
        });

        expect(result.current('NEW')).toBe('warning-main');
        expect(result.current('VALID')).toBe('success-main');
        expect(result.current('REJECTED')).toBe('error-main');
        expect(result.current()).toBe('inherit');
    });

    it('uses the given default color when the status is missing', () => {
        const { result } = renderHook(
            () => useGetValidationStatusColor('white'),
            { wrapper: themeWrapper },
        );

        expect(result.current()).toBe('white');
    });

    it('keeps the status color when a default color is given', () => {
        const { result } = renderHook(
            () => useGetValidationStatusColor('white'),
            { wrapper: themeWrapper },
        );

        expect(result.current('NEW')).toBe('warning-main');
        expect(result.current('VALID')).toBe('success-main');
        expect(result.current('REJECTED')).toBe('error-main');
    });

    it('uses the new default color when it changes', () => {
        const { result, rerender } = renderHook(
            ({ defaultColor }: { defaultColor?: string }) =>
                useGetValidationStatusColor(defaultColor),
            {
                wrapper: themeWrapper,
                initialProps: { defaultColor: 'white' },
            },
        );

        expect(result.current()).toBe('white');

        rerender({ defaultColor: 'black' });
        expect(result.current()).toBe('black');
        expect(result.current('VALID')).toBe('success-main');
        expect(result.current('NEW')).toBe('warning-main');
    });
});

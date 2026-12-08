import { renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { OrgUnit } from '../../types/orgUnit';
import { getBreadcrumbs, useOrgUnitBreadCrumbs } from './utils';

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

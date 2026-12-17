import { renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { OrgUnitParams } from '../types/orgUnit';
import { Search } from '../types/search';
import { useGetApiParams } from './useGetApiParams';

const params = { locationLimit: '1000' } as OrgUnitParams;

const belgiumSearch = (): Search => ({
    levels: '12',
    dateFrom: '01-06-2026',
    dateTo: '15-12-2026',
    hasInstances: 'true',
});

const apiSearches = (searches: [Search], asLocation = false) => {
    const { result } = renderHook(() =>
        useGetApiParams(searches, params, asLocation),
    );
    return JSON.parse(result.current.apiParams.searches);
};

describe('useGetApiParams', () => {
    it('sends the dates, parent and default validation status in the api format', () => {
        expect(apiSearches([belgiumSearch()])).toEqual([
            {
                levels: '12',
                orgUnitParentId: '12',
                dateFrom: '2026-06-01 00:00',
                dateTo: '2026-12-15 23:59',
                hasInstances: 'true',
                validation_status: 'VALID',
            },
        ]);
    });

    it("doesn't change the searches, which are also the filters' state (IA-5801: dates reset to 2020)", () => {
        const searches: [Search] = [belgiumSearch()];

        // the org units page builds the params of the list and of the map from the same searches
        const list = apiSearches(searches);
        const map = apiSearches(searches, true);

        expect(searches).toEqual([belgiumSearch()]);
        expect(map[0].dateFrom).toBe('2026-06-01 00:00');
        expect(map).toEqual(list);
    });

    it('leaves out the searches added but not searched yet', () => {
        const added: Search = { ...belgiumSearch(), isAdded: true };

        expect(
            apiSearches([belgiumSearch(), added] as unknown as [Search]),
        ).toHaveLength(1);
    });
});

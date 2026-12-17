import { beforeEach, describe, expect, it, vi } from 'vitest';

const { mockGetRequest, mockUseSnackQuery } = vi.hoisted(() => ({
    mockGetRequest: vi.fn(),
    mockUseSnackQuery: vi.fn(),
}));

vi.mock('../../../../libs/Api', () => ({
    getRequest: mockGetRequest,
}));

vi.mock('../../../../libs/apiHooks', () => ({
    useSnackQuery: mockUseSnackQuery,
}));

import { useGetDataSourcesLight } from './useGetDataSources';

const queryOf = (url: string) => new URL(url, 'http://localhost').searchParams;

describe('useGetDataSourcesLight', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('requests only the fields the dropdowns use', () => {
        useGetDataSourcesLight(true);

        const { queryKey, queryFn } = mockUseSnackQuery.mock.calls[0][0];
        queryFn();
        const params = queryOf(mockGetRequest.mock.calls[0][0]);

        expect(queryKey).toEqual(['sourcesLight', true]);
        expect(params.get('filter_empty_versions')).toBe('true');
        expect(params.get('fields')).toBe('id,name,versions,default_version');
    });

    it('maps the sources to dropdown options', () => {
        useGetDataSourcesLight();

        const { options } = mockUseSnackQuery.mock.calls[0][0];
        const belgium = {
            id: 7,
            name: 'Belgium',
            versions: [{ id: 70, number: 1 }],
            default_version: { id: 70, number: 1 },
        };

        expect(options.select({ sources: [belgium] })).toEqual([
            { value: '7', label: 'Belgium', original: belgium },
        ]);
        expect(options.select(undefined)).toEqual([]);
    });
});

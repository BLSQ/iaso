import React from 'react';
import { waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { getRequest } from 'Iaso/libs/Api';
import {
    renderWithThemeAndIntlProvider,
    TestingQueryClient,
} from '../../../../../tests/helpers';
import { Search } from '../types/search';
import { OrgUnitFilters } from './OrgUnitsFilters';

const { dataSources } = vi.hoisted(() => ({
    dataSources: [
        {
            value: '565',
            label: 'PEV',
            original: {
                id: 565,
                name: 'PEV',
                versions: [{ id: 735, number: 0 }],
                default_version: { id: 735, number: 0 },
            },
        },
    ],
}));

vi.mock('Iaso/libs/Api', async importOriginal => ({
    ...(await importOriginal<typeof import('Iaso/libs/Api')>()),
    getRequest: vi.fn(() => Promise.resolve([])),
}));
vi.mock('../hooks/requests/useGetDataSources', () => ({
    useGetDataSourcesLight: () => ({
        data: dataSources,
        isFetching: false,
    }),
}));
vi.mock('bluesquare-components', async importOriginal => ({
    ...(await importOriginal<typeof import('bluesquare-components')>()),
    DatePicker: () => null,
    InputWithInfos: () => null,
}));
vi.mock('Iaso/components/forms/ColorPicker', () => ({
    ColorPicker: () => null,
}));
vi.mock('Iaso/utils/map/LocationLimit', () => ({
    LocationLimit: () => null,
}));
vi.mock('./TreeView/OrgUnitTreeviewModal', () => ({
    OrgUnitTreeviewModal: () => null,
}));
vi.mock('../../../components/filters/DatesRange', () => ({
    default: () => null,
}));
vi.mock('../../../components/forms/InputComponent', () => ({
    default: () => null,
}));

const groupsRequests = () =>
    vi
        .mocked(getRequest)
        .mock.calls.map(([url]) => url)
        .filter(url => url.startsWith('/api/groups/dropdown/'));

const renderFilters = (search: Partial<Search>) => {
    const currentSearch = search as Search;
    return renderWithThemeAndIntlProvider(
        <OrgUnitFilters
            searches={[currentSearch]}
            searchIndex={0}
            currentSearch={currentSearch}
            onSearch={vi.fn()}
            onChangeColor={vi.fn()}
            setSearches={vi.fn()}
            currentTab="list"
            setHasLocationLimitError={vi.fn()}
            locationLimit={3000}
            setLocationLimit={vi.fn()}
            colors={[]}
        />,
    );
};

describe('OrgUnitFilters groups', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        TestingQueryClient.clear();
    });

    it('requests the groups once when the url has a version without its source', async () => {
        renderFilters({ version: '735' });

        // The source found from the version is used by the other requests, after the first render
        await waitFor(() => expect(groupsRequests()).not.toEqual([]));
        expect(groupsRequests()).toEqual(['/api/groups/dropdown/?version=735']);
    });

    it('requests the groups of the source without a version', async () => {
        renderFilters({ source: '565' });

        await waitFor(() =>
            expect(groupsRequests()).toEqual([
                '/api/groups/dropdown/?dataSource=565',
            ]),
        );
    });
});

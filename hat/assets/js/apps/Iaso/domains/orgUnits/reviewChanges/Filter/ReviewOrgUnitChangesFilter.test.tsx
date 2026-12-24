import React from 'react';
import { waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { getRequest } from 'Iaso/libs/Api';
import {
    renderWithThemeAndIntlProvider,
    TestingQueryClient,
} from '../../../../../../tests/helpers';
import { ApproveOrgUnitParams } from '../types';
import { ReviewOrgUnitChangesFilter } from './ReviewOrgUnitChangesFilter';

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
vi.mock('../../hooks/requests/useGetDataSources', () => ({
    useGetDataSourcesLight: () => ({
        data: dataSources,
        isFetching: false,
    }),
}));
vi.mock('bluesquare-components', async importOriginal => ({
    ...(await importOriginal<typeof import('bluesquare-components')>()),
    useRedirectTo: () => vi.fn(),
    useRedirectToReplace: () => vi.fn(),
    AsyncSelect: () => null,
    InputWithInfos: () => null,
}));
vi.mock('Iaso/utils/usersUtils', async importOriginal => ({
    ...(await importOriginal<typeof import('Iaso/utils/usersUtils')>()),
    useCurrentUser: () => ({ account: { modules: [] }, permissions: [] }),
}));
vi.mock('../../../dataSources/utils', () => ({
    useDefaultSourceVersion: () => ({
        source: { id: 60 },
        version: { id: 99 },
    }),
}));
vi.mock('../../../projects/hooks/requests', () => ({
    useGetProjectsDropdownOptions: () => ({ data: [], isFetching: false }),
}));
vi.mock('Iaso/components/DisplayIfUserHasPerm', () => ({
    DisplayIfUserHasPerm: () => null,
}));
vi.mock('Iaso/components/filters/UserAsyncSelect', () => ({
    UserAsyncSelect: () => null,
}));
vi.mock('Iaso/components/SearchButton', () => ({
    SearchButton: () => null,
}));
vi.mock('../../components/TreeView/OrgUnitTreeviewModal', () => ({
    OrgUnitTreeviewModal: () => null,
}));
vi.mock('../../../../components/filters/DatesRange', () => ({
    default: () => null,
}));
vi.mock('../../../../components/forms/InputComponent', () => ({
    default: () => null,
}));

const groupsRequests = () =>
    vi
        .mocked(getRequest)
        .mock.calls.map(([url]) => url)
        .filter(url => url.startsWith('/api/groups/dropdown/'));

const filter = (params: Partial<ApproveOrgUnitParams>) => (
    <ReviewOrgUnitChangesFilter params={params as ApproveOrgUnitParams} />
);

const renderFilter = (params: Partial<ApproveOrgUnitParams>) =>
    renderWithThemeAndIntlProvider(filter(params));

describe('ReviewOrgUnitChangesFilter groups', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        TestingQueryClient.clear();
    });

    it('requests the groups of the version in the url', async () => {
        renderFilter({ source_version_id: '735' });

        await waitFor(() =>
            expect(groupsRequests()).toEqual([
                '/api/groups/dropdown/?version=735',
            ]),
        );
    });

    it('requests the groups of the default version without a version in the url', async () => {
        renderFilter({});

        await waitFor(() =>
            expect(groupsRequests()).toEqual([
                '/api/groups/dropdown/?version=99',
            ]),
        );
    });

    it('requests the groups of the new version when the url changes', async () => {
        const { rerender } = renderFilter({ source_version_id: '735' });

        // Browser back to a search on another version
        rerender(filter({ source_version_id: '99' }));

        await waitFor(() =>
            expect(groupsRequests()).toEqual([
                '/api/groups/dropdown/?version=735',
                '/api/groups/dropdown/?version=99',
            ]),
        );
    });
});

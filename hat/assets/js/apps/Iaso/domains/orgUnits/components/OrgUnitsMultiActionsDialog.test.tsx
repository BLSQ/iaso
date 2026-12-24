import React from 'react';
import { waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { getRequest } from 'Iaso/libs/Api';
import {
    renderWithThemeAndIntlProvider,
    TestingQueryClient,
} from '../../../../../tests/helpers';
import { OrgUnitParams } from '../types/orgUnit';
import { OrgUnitsMultiActionsDialog } from './OrgUnitsMultiActionsDialog';

vi.mock('Iaso/libs/Api', async importOriginal => ({
    ...(await importOriginal<typeof import('Iaso/libs/Api')>()),
    getRequest: vi.fn(() => Promise.resolve([])),
}));
vi.mock('bluesquare-components', async importOriginal => ({
    ...(await importOriginal<typeof import('bluesquare-components')>()),
    useRedirectTo: () => vi.fn(),
}));
vi.mock('../../../utils/usersUtils', async importOriginal => ({
    ...(await importOriginal<typeof import('../../../utils/usersUtils')>()),
    useCurrentUser: () => ({
        permissions: [],
        account: { default_version: { id: 99, data_source: { id: 60 } } },
    }),
}));
vi.mock('../../../components/forms/InputComponent', () => ({
    default: () => null,
}));

const groupsRequests = () =>
    vi
        .mocked(getRequest)
        .mock.calls.map(([url]) => url)
        .filter(url => url.startsWith('/api/groups/dropdown/'));

const dialog = (open: boolean) => (
    <OrgUnitsMultiActionsDialog
        open={open}
        params={
            {
                searches: JSON.stringify([{ version: '735' }]),
            } as unknown as OrgUnitParams
        }
        closeDialog={vi.fn()}
        selection={{
            selectCount: 1,
            selectedItems: [],
            unSelectedItems: [],
            selectAll: false,
        }}
        saveMulti={vi.fn()}
    />
);

describe('OrgUnitsMultiActionsDialog groups', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        TestingQueryClient.clear();
    });

    it('requests the groups only once opened', async () => {
        const closed = renderWithThemeAndIntlProvider(dialog(false));
        // The org unit types are requested with the page: the requests of the closed dialog are sent
        await waitFor(() => expect(getRequest).toHaveBeenCalled());
        expect(groupsRequests()).toEqual([]);
        closed.unmount();

        renderWithThemeAndIntlProvider(dialog(true));

        await waitFor(() =>
            expect(groupsRequests()).toEqual([
                '/api/groups/dropdown/?versionIds=735',
            ]),
        );
    });
});

import React, { PropsWithChildren } from 'react';
import { renderHook, waitFor } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from 'react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { getRequest } from '../../../libs/Api';
import { FormParams } from '../types/forms';
import {
    useGetAttachments,
    useGetAttachmentsCounts,
} from './useGetAttachments';

vi.mock('../../../libs/Api', () => ({ getRequest: vi.fn() }));

const filters: FormParams = {
    formId: '3',
    search: 'logo',
    createdIn: '15-01-2025',
    fileType: 'image',
};

const getCalledUrl = async (
    useHook: (params: FormParams) => unknown,
    params: FormParams,
) => {
    const client = new QueryClient();
    const wrapper = ({ children }: PropsWithChildren) => (
        <IntlProvider locale="en">
            <QueryClientProvider client={client}>
                {children}
            </QueryClientProvider>
        </IntlProvider>
    );
    renderHook(() => useHook(params), { wrapper });
    await waitFor(() => expect(getRequest).toHaveBeenCalledTimes(1));
    const url = new URL(
        vi.mocked(getRequest).mock.calls[0][0],
        'http://iaso.test',
    );
    return { path: url.pathname, params: Object.fromEntries(url.searchParams) };
};

describe('attachments requests', () => {
    beforeEach(() => {
        vi.mocked(getRequest).mockReset().mockResolvedValue({});
    });

    it('lists the newest attachments of the form by default', async () => {
        expect(await getCalledUrl(useGetAttachments, { formId: '3' })).toEqual({
            path: '/api/formattachments/',
            params: {
                form_id: '3',
                limit: '20',
                page: '1',
                order: '-updated_at',
            },
        });
    });

    it('sends the filters, sort and page of the url to the list', async () => {
        const params = {
            ...filters,
            attachmentsOrder: 'name',
            attachmentsPage: '2',
            attachmentsPageSize: '10',
        };
        expect(await getCalledUrl(useGetAttachments, params)).toEqual({
            path: '/api/formattachments/',
            params: {
                form_id: '3',
                search: 'logo',
                created_in: '2025-01-15',
                file_type: 'image',
                limit: '10',
                page: '2',
                order: 'name',
            },
        });
    });

    it('sends the filters to the counts, without the file type', async () => {
        expect(await getCalledUrl(useGetAttachmentsCounts, filters)).toEqual({
            path: '/api/formattachments/counts/',
            params: { form_id: '3', search: 'logo', created_in: '2025-01-15' },
        });
    });
});

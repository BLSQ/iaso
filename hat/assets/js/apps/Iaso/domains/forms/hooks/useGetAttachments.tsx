import { Paginated } from 'bluesquare-components';
import { UseQueryResult } from 'react-query';
import { getRequest } from '../../../libs/Api';
import { useSnackQuery } from '../../../libs/apiHooks';
import { makeUrlWithParams } from '../../../libs/utils';
import { getApiParamDateString } from '../../../utils/dates';
import { ATTACHMENTS_DEFAULT_ORDER } from '../constants';
import {
    FormAttachment,
    FormAttachmentsCounts,
    FormParams,
} from '../types/forms';

export type FormAttachmentsApiResult = Paginated<FormAttachment>;

type FilterApiParams = {
    form_id: string;
    search?: string;
    created_in?: string;
};

type ApiParams = FilterApiParams & {
    limit: string;
    page: string;
    order: string;
    file_type?: string;
};

const getFilterApiParams = (params: FormParams): FilterApiParams => ({
    form_id: params.formId,
    search: params.search || undefined,
    created_in: getApiParamDateString(params.createdIn) ?? undefined,
});

const getApiParams = (params: FormParams): ApiParams => ({
    ...getFilterApiParams(params),
    limit: params.attachmentsPageSize || '20',
    page: params.attachmentsPage || '1',
    order: params.attachmentsOrder || ATTACHMENTS_DEFAULT_ORDER,
    file_type: params.fileType || undefined,
});

const FORM_ATTACHMENTS_URL = '/api/formattachments';

export const useGetAttachments = (
    params: FormParams,
): UseQueryResult<FormAttachmentsApiResult, Error> => {
    const queryKey: any[] = ['formAttachments', params];
    const url = makeUrlWithParams(
        `${FORM_ATTACHMENTS_URL}/`,
        getApiParams(params),
    );
    return useSnackQuery({
        queryKey,
        queryFn: () => getRequest(url),
        options: {
            retry: false,
            enabled: Boolean(params.formId),
            keepPreviousData: true,
        },
    });
};

export const useGetAttachmentsCounts = (
    params: FormParams,
): UseQueryResult<FormAttachmentsCounts, Error> => {
    const apiParams = getFilterApiParams(params);
    const queryKey: any[] = ['formAttachments', 'counts', apiParams];
    const url = makeUrlWithParams(
        `${FORM_ATTACHMENTS_URL}/counts/` + '',
        apiParams,
    );
    return useSnackQuery({
        queryKey,
        queryFn: () => getRequest(url),
        options: {
            retry: false,
            enabled: Boolean(params.formId),
            keepPreviousData: true,
        },
    });
};

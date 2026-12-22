import moment from 'moment';
import { apiDateFormat, dateFormat } from 'Iaso/utils/dates';
import { useApiParams } from '../../../hooks/useApiParams';
import { getRequest } from '../../../libs/Api';
import { useSnackQuery } from '../../../libs/apiHooks';

const defaultTableParams = {
    page: 1,
    limit: 20,
    order: '-created_at',
};

const apiUrl = '/api/formversions';

const toApiDate = (date?: string): string | undefined =>
    date ? moment(date, dateFormat).format(apiDateFormat) : undefined;

export const useGetFormVersions = ({
    formId,
    params,
}: {
    formId: number;
    params: Record<string, any>;
}) => {
    const { order, page, pageSize, versionsCreatedBy, versionsCreatedIn } =
        params;
    const apiParams = useApiParams(
        {
            form_id: formId,
            order,
            page,
            pageSize,
            created_by_ids: versionsCreatedBy,
            created_in: toApiDate(versionsCreatedIn),
        },
        defaultTableParams,
    );
    const queryString = new URLSearchParams(apiParams).toString();
    return useSnackQuery({
        queryKey: ['formVersions', formId, queryString],
        queryFn: () => getRequest(`${apiUrl}/?${queryString}`),
        options: {
            keepPreviousData: true,
            staleTime: 60000,
            cacheTime: 60000,
        },
    });
};

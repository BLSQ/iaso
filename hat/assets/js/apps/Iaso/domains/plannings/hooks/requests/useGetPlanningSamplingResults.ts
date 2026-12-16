import { UseQueryResult } from 'react-query';
import { getRequest } from 'Iaso/libs/Api';
import { useSnackQuery } from 'Iaso/libs/apiHooks';
import { PaginatedResponse } from '../../../app/types';
import { getSamplingStatus } from '../../components/sampling/utils';
import { SAMPLINGS_API_URL } from '../../constants';
import { SamplingResult } from '../../types';

export const tableDefaults = {
    limit: 5,
    order: '-created_at',
};
const RUNNING_SAMPLING_REFRESH_MS = 10000;

const hasRunningSampling = (
    data?: PaginatedResponse<SamplingResult>,
): boolean =>
    Boolean(
        data?.results?.some(
            sampling => getSamplingStatus(sampling) === 'running',
        ),
    );

export const useGetPlanningSamplings = (
    planningId: number | undefined,
    page: number,
    enabled: boolean,
): UseQueryResult<PaginatedResponse<SamplingResult>, Error> => {
    const queryString = new URLSearchParams({
        planning_id: `${planningId}`,
        page: `${page}`,
        limit: `${tableDefaults.limit}`,
        order: tableDefaults.order,
    }).toString();
    return useSnackQuery({
        queryKey: ['planningSamplingResults', planningId, page],
        queryFn: () => getRequest(`${SAMPLINGS_API_URL}?${queryString}`),
        options: {
            enabled: enabled && Boolean(planningId),
            keepPreviousData: true,
            refetchInterval: data =>
                hasRunningSampling(data) ? RUNNING_SAMPLING_REFRESH_MS : false,
        },
    });
};

export const getPlanningSamplingQueryKey = (samplingId?: number | null) => [
    'planningSampling',
    samplingId,
];

export const useGetPlanningSampling = (
    samplingId?: number | null,
): UseQueryResult<SamplingResult, Error> =>
    useSnackQuery({
        queryKey: getPlanningSamplingQueryKey(samplingId),
        queryFn: () => getRequest(`${SAMPLINGS_API_URL}${samplingId}/`),
        options: {
            enabled: Boolean(samplingId),
            staleTime: Infinity,
        },
    });

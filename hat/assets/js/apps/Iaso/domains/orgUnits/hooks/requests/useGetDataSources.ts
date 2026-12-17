import { UseQueryResult } from 'react-query';

import { getRequest } from '../../../../libs/Api';
import { useSnackQuery } from '../../../../libs/apiHooks';

import { DropdownOptionsWithOriginal } from '../../../../types/utils';

import { staleTime } from '../../config';
import { DataSourceLight, DataSourcesLightApi } from '../../types/dataSources';

export type DataSourceLightOption = DropdownOptionsWithOriginal<
    string,
    DataSourceLight
>;

const getDataSourcesLight = (
    filterEmptyVersions = false,
): Promise<DataSourcesLightApi> => {
    // Only the fields the dropdowns use: no org units counts, credentials or projects.
    return getRequest(
        `/api/datasources/?filter_empty_versions=${filterEmptyVersions}&fields=id,name,versions,default_version`,
    );
};

export const useGetDataSourcesLight = (
    filterEmptyVersions = false,
): UseQueryResult<DataSourceLightOption[], Error> => {
    return useSnackQuery({
        queryKey: ['sourcesLight', filterEmptyVersions],
        queryFn: () => getDataSourcesLight(filterEmptyVersions),
        options: {
            staleTime,
            select: (data: DataSourcesLightApi): DataSourceLightOption[] =>
                (data?.sources ?? []).map(dataSource => ({
                    value: dataSource.id.toString(),
                    label: dataSource.name,
                    original: dataSource,
                })),
        },
    });
};

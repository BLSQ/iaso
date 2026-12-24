import { getTableUrl } from 'bluesquare-components';
import { getFromDateString, getToDateString } from '../../../utils/dates';
import { OrgUnitParams } from '../types/orgUnit';
import { Search } from '../types/search';

export type ApiParams = {
    order: string;
    page?: string;
    limit: string;
    searches: string;
    asLocation?: string;
    locationLimit: string;
    fields?: string;
};

type Result = {
    apiParams: ApiParams;
    getUrl: (
        toExport: boolean,
        exportType: string,
        asLocation?: boolean,
    ) => string;
    getParquetUrl: (extraFields?: string[]) => string;
};

// the parquet export only accepts the filters (no pagination, fields...), and not the table order: it can't be
// ordered by instances_count (not computed for parquet)
export const getOrgUnitsParquetUrl = (
    searches: string,
    extraFields: string[] = [],
): string => {
    const urlParams = new URLSearchParams({ searches, parquet: 'true' });
    if (extraFields.length > 0) {
        urlParams.append('extra_fields', extraFields.join(','));
    }
    return `/api/orgunits/?${urlParams}`;
};

export const useGetApiParams = (
    searches: [Search],
    params: OrgUnitParams,
    asLocation = false,
): Result => {
    // new objects: the searches are also the filters' state, which must keep the picker's date format
    const tempSearches = searches
        .filter(s => !s.isAdded)
        .map(s => ({
            ...s,
            orgUnitParentId: s.levels,
            dateFrom: getFromDateString(s.dateFrom) || undefined,
            dateTo: getToDateString(s.dateTo) || undefined,
            validation_status: s.validation_status ?? 'VALID',
        }));

    const apiParams: ApiParams = {
        limit: params.pageSize ? params.pageSize : '20',
        order: params.order ? params.order : '-updated_at',
        page: params.page ? params.page : '1',
        searches: JSON.stringify(tempSearches),
        locationLimit: params.locationLimit,
        fields: params.fields,
    };

    if (asLocation) {
        apiParams.asLocation = 'true';
        apiParams.limit = apiParams.locationLimit;
        delete apiParams.page;
    }
    const getUrl = (toExport: boolean, exportType: string) =>
        getTableUrl('orgunits', apiParams, toExport, exportType, asLocation);
    const getParquetUrl = (extraFields: string[] = []) =>
        getOrgUnitsParquetUrl(apiParams.searches, extraFields);
    return {
        apiParams,
        getUrl,
        getParquetUrl,
    };
};

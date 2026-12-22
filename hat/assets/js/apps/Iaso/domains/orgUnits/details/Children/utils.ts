import { getOrgUnitsParquetUrl } from '../../hooks/useGetApiParams';

// params of the table: the other ones are filters
const TABLE_PARAMS = ['order', 'limit', 'page'];

/** the parquet export only accepts the filters as a search, not as query params like the other formats */
export const getChildrenParquetUrl = (
    queryString: string,
    extraFields: string[] = [],
): string => {
    const search = Object.fromEntries(
        [...new URLSearchParams(queryString)].filter(
            ([key]) => !TABLE_PARAMS.includes(key),
        ),
    );
    return getOrgUnitsParquetUrl(JSON.stringify([search]), extraFields);
};

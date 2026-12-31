import { describe, expect, it } from 'vitest';
import { getChildrenParquetUrl } from './utils';

const parse = (url: string) => {
    const { pathname, searchParams } = new URL(url, 'http://localhost');
    const { searches, ...params } = Object.fromEntries(searchParams);
    return { pathname, params, searches: JSON.parse(searches) };
};

describe('getChildrenParquetUrl', () => {
    it('sends the filters of the tab as one search, without the table params', () => {
        const url = getChildrenParquetUrl(
            'parent_id=1&validation_status=all&search=Namur+%26+co&order=-instances_count&limit=10&page=2',
        );

        // any other param is refused by the parquet export
        expect(parse(url)).toEqual({
            pathname: '/api/orgunits/',
            params: { parquet: 'true' },
            searches: [
                {
                    parent_id: '1',
                    validation_status: 'all',
                    search: 'Namur & co',
                },
            ],
        });
    });

    it('adds the extra fields of the variant', () => {
        const url = getChildrenParquetUrl(
            'orgUnitParentId=1&onlyDirectChildren=false',
            ['groups_exploded', 'simplified_geom_geojson'],
        );

        expect(parse(url)).toEqual({
            pathname: '/api/orgunits/',
            params: {
                parquet: 'true',
                extra_fields: 'groups_exploded,simplified_geom_geojson',
            },
            searches: [{ orgUnitParentId: '1', onlyDirectChildren: 'false' }],
        });
    });
});

import { useSafeIntl } from 'bluesquare-components';
import {
    DownloadOption,
    useDownloadOption,
} from '../../../components/DownloadMenuButton';
import MESSAGES from '../messages';

// variants of the parquet export, in a sub menu of the download button
const PARQUET_VARIANTS = [
    { key: 'parquet_basic', message: MESSAGES.parquetBasic, extraFields: [] },
    {
        key: 'parquet_groups',
        message: MESSAGES.parquetWithGroups,
        extraFields: ['groups_exploded'],
    },
    {
        key: 'parquet_simplified_geom',
        message: MESSAGES.parquetWithSimplifiedGeom,
        extraFields: ['simplified_geom_geojson'],
    },
    {
        key: 'parquet_groups_simplified_geom',
        message: MESSAGES.parquetWithGroupsAndSimplifiedGeom,
        extraFields: ['groups_exploded', 'simplified_geom_geojson'],
    },
];

/** the parquet option of the org units download menus, with its sub menu */
export const useParquetDownloadOption = (
    getParquetUrl: (extraFields?: string[]) => string,
): DownloadOption => {
    const { formatMessage } = useSafeIntl();
    const downloadOption = useDownloadOption();
    return {
        ...downloadOption('parquet', getParquetUrl()),
        subOptions: PARQUET_VARIANTS.map(variant => ({
            key: variant.key,
            label: formatMessage(variant.message),
            url: getParquetUrl(variant.extraFields),
            extension: 'parquet',
        })),
    };
};

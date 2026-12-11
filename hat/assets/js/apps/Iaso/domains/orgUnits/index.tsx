import React, {
    FunctionComponent,
    useCallback,
    useMemo,
    useState,
} from 'react';
import Box from '@mui/material/Box/Box';
import Tab from '@mui/material/Tab/Tab';
import Tabs from '@mui/material/Tabs/Tabs';
import makeStyles from '@mui/styles/makeStyles/makeStyles';
import {
    commonStyles,
    LoadingSpinner,
    makeRedirectionUrl,
    useSafeIntl,
} from 'bluesquare-components';
import { useNavigate } from 'react-router-dom';
import { MainWrapper } from 'Iaso/components/MainWrapper';
import { getColor, useGetColors } from 'Iaso/hooks/useGetColors';
import { SxStyles } from 'Iaso/types/general';
import {
    DownloadMenuButton,
    useDownloadOption,
} from '../../components/DownloadMenuButton';
import TopBar from '../../components/nav/TopBarComponent';
import { baseUrls } from '../../constants/urls';
import { useParamsObject } from '../../routing/hooks/useParamsObject';
import { OrgUnitFiltersContainer } from './components/OrgUnitFiltersContainer';
import { OrgUnitsMap } from './components/OrgUnitsMap';
import { TableList } from './components/TableList';
import { useBulkSaveOrgUnits } from './hooks/requests/useBulkSaveOrgUnits';
import {
    useGetOrgUnits,
    useGetOrgUnitsLocations,
} from './hooks/requests/useGetOrgUnits';
import { useGetApiParams } from './hooks/useGetApiParams';
import MESSAGES from './messages';
import { OrgUnitParams } from './types/orgUnit';
import { Search } from './types/search';

import { decodeSearch } from './utils';

const styles: SxStyles = {
    mainWrapper: {
        top: 48,
        '& .MuiSpeedDial-directionUp, &.MuiSpeedDial-directionLeft': {
            position: 'fixed',
        },
    },
};

const useStyles = makeStyles(theme => ({
    ...commonStyles(theme),
    tabs: {
        ...commonStyles(theme).tabs,
        padding: 0,
    },
    hiddenOpacity: {
        position: 'absolute',
        top: '0px',
        left: '0px',
        zIndex: '-100',
        opacity: '0',
        width: '100%',
    },
}));

const baseUrl = baseUrls.orgUnits;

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
export const OrgUnits: FunctionComponent = () => {
    // HOOKS
    const params = useParamsObject(baseUrl) as unknown as OrgUnitParams;
    const navigate = useNavigate();
    const classes: Record<string, string> = useStyles();
    const { formatMessage } = useSafeIntl();
    const downloadOption = useDownloadOption();
    // HOOKS

    // STATE
    const [tab, setTab] = useState<string>(params.tab ?? 'list');
    // STATE

    // MEMO
    const searches: [Search] = useMemo(() => {
        return decodeSearch(params.searches);
    }, [params.searches]);
    const canExportParquet = searches.filter(s => !s.isAdded).length <= 1;
    // MEMO

    // CUSTOM HOOKS
    const { getUrl, getParquetUrl, apiParams } = useGetApiParams(
        searches,
        params,
    );
    const { apiParams: apiParamsLocations } = useGetApiParams(
        searches,
        params,
        true,
    );
    // CUSTOM HOOKS

    // getParquetUrl changes at each render: no memo
    const parquetSubOptions = PARQUET_VARIANTS.map(variant => ({
        key: variant.key,
        label: formatMessage(variant.message),
        url: getParquetUrl(variant.extraFields),
        extension: 'parquet',
    }));

    // REQUESTS HOOKS
    const { mutateAsync: saveMulti, isLoading: isSavingMulti } =
        useBulkSaveOrgUnits();
    const { data: orgUnitsData, isFetching: isFetchingOrgUnits } =
        useGetOrgUnits({
            params: apiParams,
        });
    const {
        data: orgUnitsDataLocation,
        isFetching: isFetchingOrgUnitsDataLocation,
    } = useGetOrgUnitsLocations({
        params: apiParamsLocations,
        searches,
        enabled: tab === 'map',
    });
    // REQUESTS HOOKS
    const { data: colors } = useGetColors(true);
    const getSearchColor = useCallback(
        currentSearchIndex => {
            const currentSearch = searches[currentSearchIndex];
            let currentColor;
            if (currentSearch) {
                currentColor = currentSearch.color;
            }
            if (!currentColor) {
                currentColor = getColor(currentSearchIndex, colors);
            } else {
                currentColor = `#${currentColor}`;
            }
            return currentColor;
        },
        [searches, colors],
    );

    const onSearch = useCallback(
        (newParams: OrgUnitParams) => {
            const tempParams = {
                ...newParams,
                searches: JSON.stringify(newParams.searches),
            };
            navigate(makeRedirectionUrl(baseUrl, tempParams), {
                replace: true,
            });
        },
        [navigate],
    );
    // TABS
    const handleChangeTab = useCallback(
        (newtab: string) => {
            setTab(newtab);
            const newParams = {
                ...params,
                tab: newtab,
            };
            navigate(makeRedirectionUrl(baseUrl, newParams));
        },
        [params, navigate],
    );
    // TABS

    const isLoading =
        isFetchingOrgUnits ||
        isSavingMulti ||
        (tab === 'map' && isFetchingOrgUnitsDataLocation);
    return (
        <>
            {isLoading && <LoadingSpinner fixed={false} absolute />}
            <TopBar title={formatMessage(MESSAGES.title)} disableShadow />

            <MainWrapper sx={styles.mainWrapper}>
                <OrgUnitFiltersContainer
                    params={params}
                    onSearch={onSearch}
                    currentTab={tab}
                    paramsSearches={searches || []}
                    counts={(!isLoading && orgUnitsData?.counts) || []}
                    colors={colors || []}
                />
                {tab === 'list' &&
                    orgUnitsData &&
                    orgUnitsData?.orgunits?.length > 0 && (
                        <Box
                            mb={2}
                            mt={2}
                            mr={4}
                            display="flex"
                            justifyContent="flex-end"
                        >
                            <DownloadMenuButton
                                options={[
                                    downloadOption('csv', getUrl(true, 'csv')),
                                    downloadOption(
                                        'xlsx',
                                        getUrl(true, 'xlsx'),
                                    ),
                                    downloadOption(
                                        'gpkg',
                                        getUrl(true, 'gpkg'),
                                    ),
                                    // the parquet export doesn't support multiple searches
                                    ...(canExportParquet
                                        ? [
                                              {
                                                  ...downloadOption(
                                                      'parquet',
                                                      getParquetUrl(),
                                                  ),
                                                  subOptions: parquetSubOptions,
                                              },
                                          ]
                                        : []),
                                ]}
                            />
                        </Box>
                    )}

                <Box px={4}>
                    <Tabs
                        value={tab}
                        classes={{
                            root: classes.tabs,
                        }}
                        className={classes.marginBottom}
                        indicatorColor="primary"
                        onChange={(event, newtab) => handleChangeTab(newtab)}
                    >
                        <Tab
                            value="list"
                            label={formatMessage(MESSAGES.list)}
                        />
                        <Tab value="map" label={formatMessage(MESSAGES.map)} />
                    </Tabs>
                    {tab === 'list' && (
                        <TableList
                            params={params}
                            saveMulti={saveMulti}
                            orgUnitsData={orgUnitsData}
                        />
                    )}

                    <Box className={tab === 'map' ? '' : classes.hiddenOpacity}>
                        <Box className={classes.containerMarginNeg}>
                            <OrgUnitsMap
                                params={params}
                                getSearchColor={getSearchColor}
                                orgUnits={
                                    orgUnitsDataLocation || {
                                        locations: [],
                                        shapes: [],
                                    }
                                }
                            />
                        </Box>
                    </Box>
                </Box>
            </MainWrapper>
        </>
    );
};

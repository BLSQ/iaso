import React, { useCallback, useMemo, useState } from 'react';
import Box from '@mui/material/Box/Box';
import Grid from '@mui/material/Grid/Grid';
import Tooltip from '@mui/material/Tooltip/Tooltip';
import makeStyles from '@mui/styles/makeStyles/makeStyles';
import {
    LoadingSpinner,
    commonStyles,
    selectionInitialState,
    setTableSelection,
    useRedirectToReplace,
    useSafeIntl,
} from 'bluesquare-components';
import { useQueryClient } from 'react-query';
import { PiiRestrictedBanner } from 'Iaso/components/PiiRestrictedBanner';
import { DisplayIfUserHasPerm } from '../../components/DisplayIfUserHasPerm';
import {
    DownloadMenuButton,
    useDownloadOption,
} from '../../components/DownloadMenuButton';
import { TopBarWithTabs } from '../../components/nav/TopBarWithTabs';
import snackMessages from '../../components/snackBars/messages';
import { TableWithDeepLink } from '../../components/tables/TableWithDeepLink';
import { baseUrls } from '../../constants/urls';
import { useSnackQuery } from '../../libs/apiHooks';
import { useParamsObject } from '../../routing/hooks/useParamsObject';
import * as Permission from '../../utils/permissions';
import { useLocale } from '../app/contexts/LocaleContext';
import { useGetPossibleFields } from '../forms/hooks/useGetPossibleFields';
import { createInstance } from './actions';
import { CreateReAssignDialog } from './components/CreateReAssignDialogComponent';
import InstancesFiltersComponent from './components/InstancesFiltersComponent';
import { InstancesMap } from './components/InstancesMap/InstancesMap';
import { PaginatedInstancesFilesList } from './components/PaginatedInstancesFilesList';
import MESSAGES from './messages';
import {
    fetchFormDetailsForInstance,
    fetchInstancesAsDict,
    fetchInstancesAsLocation,
} from './requests';
import {
    getEndpointUrl,
    getExportUrl,
    getLocationEndpointUrl,
    useGetFilters,
    useSelectionActions,
} from './utils/index';

const baseUrl = baseUrls.instances;

const useStyles = makeStyles(theme => ({
    ...commonStyles(theme),
    selectColmunsContainer: {
        paddingRight: theme.spacing(4),
        position: 'relative',
        top: -theme.spacing(2),
    },
}));

type Tab = 'list' | 'map' | 'files';

const Instances = () => {
    const params = useParamsObject(baseUrl);

    const isSearchActive = params?.isSearchActive === 'true';
    const classes: Record<string, string> = useStyles();
    const { formatMessage } = useSafeIntl();
    const { locale } = useLocale();
    const downloadOption = useDownloadOption();
    const queryClient = useQueryClient();
    const redirectToReplace = useRedirectToReplace();
    const [selection, setSelection] = useState(selectionInitialState);
    const [tableColumns, setTableColumns] = useState([]);
    const [tab, setTab] = useState<Tab>((params.tab as Tab) ?? 'list');

    const [formIds, setFormIds] = useState(params.formIds?.split(','));
    const formId = formIds?.length === 1 ? formIds[0] : undefined;
    const showTable = tab === 'list' && tableColumns.length > 0;
    const { possibleFields, isFetchingForm: isLoadingPossibleFields } =
        useGetPossibleFields(formId ? parseInt(formId, 10) : undefined);
    const fieldsSearchApi = useMemo(() => {
        let newFieldsSearch = params.fieldsSearch;

        possibleFields.forEach(field => {
            if (newFieldsSearch?.includes(field.fieldKey)) {
                newFieldsSearch = newFieldsSearch.replace(
                    field.fieldKey,
                    field.name,
                );
            }
        });
        return possibleFields.length === 0 ? undefined : newFieldsSearch;
    }, [params.fieldsSearch, possibleFields]);
    const apiParams = useMemo(
        () => ({ ...params, fieldsSearch: fieldsSearchApi }),
        [fieldsSearchApi, params],
    );

    // Data for the map
    const { data: instancesSmall, isLoading: loadingMap } = useSnackQuery(
        ['instances', 'small', apiParams],
        () => fetchInstancesAsLocation(getLocationEndpointUrl(apiParams)),
        snackMessages.fetchInstanceLocationError,
        {
            enabled: params.tab === 'map',
        },
    );
    const { data, isFetching: fetchingList } = useSnackQuery({
        queryKey: ['instances', apiParams, showTable],
        queryFn: () => fetchInstancesAsDict(getEndpointUrl(apiParams, false)),
        snackErrorMsg: snackMessages.fetchInstanceDictError,
        options: {
            keepPreviousData: true,
            enabled: !isLoadingPossibleFields && showTable && isSearchActive,
        },
    });
    // Move to delete when we port dialog to react-query
    const refetchInstances = () => queryClient.invalidateQueries(['instances']);

    const { data: formDetails } = useSnackQuery(
        ['forms', formId],
        () => fetchFormDetailsForInstance(formId),
        undefined,
        { enabled: Boolean(formId) },
    );
    const labelKeys = formDetails?.label_keys ?? [];
    const formName = formDetails?.name ?? '';
    const periodType = formDetails?.period_type;
    const orgUnitTypes = formDetails?.org_unit_type_ids ?? [];

    const handleChangeTab = useCallback(
        (newTab: Tab) => {
            const newParams = {
                ...params,
                tab: newTab,
            };
            setTab(newTab);
            redirectToReplace(baseUrl, newParams);
        },
        [params, redirectToReplace],
    );

    const onSearch = useCallback(
        (newParams: Record<string, string | undefined>) => {
            setSelection(selectionInitialState);
            redirectToReplace(baseUrl, newParams);
        },
        [redirectToReplace],
    );
    const isSingleFormSearch = params.formIds?.split(',').length === 1;
    const filters = useGetFilters(params);
    const selectionActions = useSelectionActions(
        filters,
        () => refetchInstances(),
        params.showDeleted === 'true',
        classes,
    );

    const title =
        formIds?.length === 1
            ? `${formatMessage(MESSAGES.title)}: ${formName}`
            : formatMessage(MESSAGES.titleMulti);
    const topBarTabs = useMemo(
        () => [
            { value: 'list' as const, label: formatMessage(MESSAGES.list) },
            { value: 'map' as const, label: formatMessage(MESSAGES.map) },
            { value: 'files' as const, label: formatMessage(MESSAGES.files) },
        ],
        [formatMessage],
    );

    return (
        <section className={classes.relativeContainer}>
            <TopBarWithTabs
                title={title}
                tabs={topBarTabs}
                tab={tab}
                handleChangeTab={handleChangeTab}
            />
            <Box className={classes.containerFullHeightPadded}>
                <PiiRestrictedBanner sx={{ mb: 2 }} />
                <InstancesFiltersComponent
                    params={params}
                    onSearch={onSearch}
                    possibleFields={possibleFields}
                    setFormIds={setFormIds}
                    periodType={periodType}
                    setTableColumns={setTableColumns}
                    baseUrl={baseUrl}
                    labelKeys={labelKeys}
                    formDetails={formDetails}
                    tableColumns={tableColumns}
                    tab={tab}
                />
                {tab === 'list' && isSingleFormSearch && (
                    <Grid container spacing={0} alignItems="center">
                        <Grid xs={12} item className={classes.textAlignRight}>
                            <DisplayIfUserHasPerm
                                permissions={[Permission.SUBMISSIONS_UPDATE]}
                            >
                                <Box
                                    display="flex"
                                    justifyContent="flex-end"
                                    mb={2}
                                >
                                    <CreateReAssignDialog
                                        iconProps={{}}
                                        titleMessage={
                                            MESSAGES.instanceCreationDialogTitle
                                        }
                                        confirmMessage={
                                            MESSAGES.instanceCreateAction
                                        }
                                        formType={{
                                            periodType,
                                            id: params.formIds,
                                        }}
                                        cancelMessage={undefined}
                                        orgUnitTypes={orgUnitTypes}
                                        onCreateOrReAssign={payload =>
                                            createInstance(payload)
                                        }
                                    />
                                </Box>
                            </DisplayIfUserHasPerm>
                        </Grid>
                    </Grid>
                )}
                {isSearchActive && (
                    <Box display="flex" justifyContent="flex-end">
                        <Tooltip
                            title={
                                isSingleFormSearch
                                    ? ''
                                    : formatMessage(MESSAGES.filterParam)
                            }
                            arrow
                        >
                            <Box>
                                <DownloadMenuButton
                                    options={[
                                        downloadOption(
                                            'csv',
                                            getExportUrl(params, 'csv', locale),
                                        ),
                                        downloadOption(
                                            'xlsx',
                                            getExportUrl(
                                                params,
                                                'xlsx',
                                                locale,
                                            ),
                                        ),
                                        downloadOption(
                                            'parquet',
                                            getExportUrl(params, 'parquet'),
                                        ),
                                    ]}
                                    disabled={!isSingleFormSearch}
                                />
                            </Box>
                        </Tooltip>
                    </Box>
                )}
                {showTable && (
                    <TableWithDeepLink
                        data={data?.instances ?? []}
                        pages={data?.pages}
                        count={data?.count}
                        params={params}
                        columns={tableColumns}
                        baseUrl={baseUrl}
                        multiSelect
                        defaultSorted={[{ id: 'updated_at', desc: true }]}
                        selectionActions={selectionActions}
                        selection={selection}
                        setTableSelection={(
                            selectionType,
                            items,
                            totalCount,
                        ) => {
                            setSelection(
                                setTableSelection(
                                    selection,
                                    selectionType,
                                    items,
                                    totalCount,
                                ),
                            );
                        }}
                        extraProps={{
                            loading: fetchingList,
                        }}
                        noDataMessage={
                            !isSearchActive
                                ? MESSAGES.searchToSeeSubmissions
                                : undefined
                        }
                    />
                )}
                {tab === 'map' && (
                    <div className={classes.containerMarginNeg}>
                        {loadingMap && <LoadingSpinner absolute />}
                        <InstancesMap
                            instances={instancesSmall || []}
                            fetching={loadingMap}
                        />
                    </div>
                )}
                {tab === 'files' && (
                    <PaginatedInstancesFilesList
                        params={params}
                        updateParams={onSearch}
                    />
                )}
            </Box>
        </section>
    );
};

export default Instances;

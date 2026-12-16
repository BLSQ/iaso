import React, {
    FunctionComponent,
    useCallback,
    useEffect,
    useMemo,
    useState,
} from 'react';

import SearchIcon from '@mui/icons-material/Search';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Grid from '@mui/material/Grid/Grid';
import makeStyles from '@mui/styles/makeStyles/makeStyles';

import {
    commonStyles,
    useRedirectTo,
    useSafeIntl,
} from 'bluesquare-components';

import {
    useApiTeamsDropdownList,
    useApiTeamsRetrieve,
} from 'Iaso/api/teams/endpoints/teams/teams';
import DatesRange from 'Iaso/components/filters/DatesRange';
import { UserAsyncSelect } from 'Iaso/components/filters/UserAsyncSelect';
import { UserOrgUnitRestriction } from 'Iaso/components/UserOrgUnitRestriction';
import {
    SHOW_BENEFICIARY_TYPES_IN_LIST_MENU,
    hasFeatureFlag,
} from 'Iaso/utils/featureFlags';
import { LocationLimit } from 'Iaso/utils/map/LocationLimit';

import { useCurrentUser } from 'Iaso/utils/usersUtils';
import DownloadButtonsComponent from '../../../components/DownloadButtonsComponent';
import InputComponent from '../../../components/forms/InputComponent';
import { useFindCustomComponent } from '../../../plugins/hooks/customComponents';

import { OrgUnitTreeviewModal } from '../../orgUnits/components/TreeView/OrgUnitTreeviewModal';
import { useGetOrgUnit } from '../../orgUnits/components/TreeView/requests';
import { useGetGroupDropdown } from '../../orgUnits/hooks/requests/useGetGroups';
import { baseUrl } from '../config';
import {
    useGetEntitiesApiParams,
    useGetEntityTypesDropdown,
} from '../hooks/requests';
import { useFiltersParams } from '../hooks/useFiltersParams';
import MESSAGES from '../messages';
import { Filters as FilterType, Params } from '../types/filters';
import { EntitiesQueryBuilder } from './EntitiesQuerybuilder';

const useStyles = makeStyles(theme => ({
    ...commonStyles(theme),
}));

type Props = {
    params: Params;
    isFetching: boolean;
    isSearchActive: boolean;
};

const Filters: FunctionComponent<Props> = ({
    params,
    isFetching,
    isSearchActive,
}) => {
    const getParams = useFiltersParams();
    const currentUser = useCurrentUser();
    const classes: Record<string, string> = useStyles();
    const { formatMessage } = useSafeIntl();
    const redirectTo = useRedirectTo();
    const [filters, setFilters] = useState<FilterType>({
        search: params.search,
        location: params.location,
        dateFrom: params.dateFrom,
        dateTo: params.dateTo,
        submitterId: params.submitterId,
        submitterTeamId: params.submitterTeamId,
        entityTypeIds: params.entityTypeIds,
        locationLimit: params.locationLimit,
        groups: params.groups,
        fieldsSearch: params.fieldsSearch,
        showDeleted: params.showDeleted,
        location_type: params.location_type || 'registration',
    });

    useEffect(() => {
        setFilters({
            search: params.search,
            location: params.location,
            dateFrom: params.dateFrom,
            dateTo: params.dateTo,
            submitterId: params.submitterId,
            submitterTeamId: params.submitterTeamId,
            entityTypeIds: params.entityTypeIds,
            locationLimit: params.locationLimit,
            groups: params.groups,
            fieldsSearch: params.fieldsSearch,
            showDeleted: params.showDeleted,
            location_type: params.location_type || 'registration',
        });
    }, [params]);
    const [filtersUpdated, setFiltersUpdated] = useState(false);
    const [initialOrgUnitId, setInitialOrgUnitId] = useState(params?.location);

    const { data: initialOrgUnit } = useGetOrgUnit(initialOrgUnitId);

    const { data: types, isFetching: isFetchingTypes } =
        useGetEntityTypesDropdown();
    const { data: teamOptions } = useApiTeamsDropdownList();
    const TeamsFilterOverride = useFindCustomComponent(
        'iaso.entities.label.submitterTeam',
    );
    const { data: selectedTeam } = useApiTeamsRetrieve(
        !TeamsFilterOverride && filters?.submitterTeamId
            ? parseInt(filters.submitterTeamId, 10)
            : 0,
        {
            query: {
                enabled: !TeamsFilterOverride && !!filters?.submitterTeamId,
            },
        },
    );
    const dataSourceId = currentUser?.account?.default_version?.data_source?.id;
    const sourceVersionId = currentUser?.account?.default_version?.id;
    const { data: groups, isFetching: isFetchingGroups } = useGetGroupDropdown({
        dataSourceId,
        sourceVersionId,
    });

    const locationTypeOptions = useMemo(
        () => [
            {
                label: formatMessage(MESSAGES.registration),
                value: 'registration',
            },
            {
                label: formatMessage(MESSAGES.residence),
                value: 'residence',
            },
        ],
        [formatMessage],
    );

    const fieldsSearchJson = filters.fieldsSearch
        ? JSON.parse(filters.fieldsSearch)
        : undefined;

    const searchEnabled = filtersUpdated || !isSearchActive;
    const handleSearch = useCallback(() => {
        if (searchEnabled) {
            setFiltersUpdated(false);
            const tempParams: Params = getParams(params, filters);
            tempParams.isSearchActive = 'true';
            redirectTo(baseUrl, tempParams);
        }
    }, [searchEnabled, getParams, params, filters, redirectTo]);

    const handleChange = useCallback((key, value) => {
        setFiltersUpdated(true);
        if (key === 'location') {
            setInitialOrgUnitId(value);
        }
        setFilters(prevFilters => ({
            ...prevFilters,
            [key]: value,
        }));
    }, []);
    const handleTeamChange = useCallback((key, value) => {
        setFiltersUpdated(true);
        setFilters(prevFilters => ({
            ...prevFilters,
            [key]: value,
            submitterId: undefined,
        }));
    }, []);

    const { url: apiUrl } = useGetEntitiesApiParams(params);
    return (
        <Box mb={1}>
            <UserOrgUnitRestriction />

            <Grid container spacing={2}>
                <Grid item xs={12} sm={6} md={3}>
                    <InputComponent
                        keyValue="search"
                        onChange={handleChange}
                        value={filters.search}
                        type="search"
                        label={MESSAGES.search}
                        onEnterPressed={handleSearch}
                    />
                    {!hasFeatureFlag(
                        currentUser,
                        SHOW_BENEFICIARY_TYPES_IN_LIST_MENU,
                    ) && (
                        <InputComponent
                            keyValue="entityTypeIds"
                            onChange={handleChange}
                            value={filters.entityTypeIds}
                            type="select"
                            loading={isFetchingTypes}
                            label={MESSAGES.types}
                            options={types}
                            multi
                        />
                    )}

                    {hasFeatureFlag(
                        currentUser,
                        SHOW_BENEFICIARY_TYPES_IN_LIST_MENU,
                    ) && (
                        <InputComponent
                            type="select"
                            multi
                            disabled={isFetchingGroups}
                            keyValue="groups"
                            onChange={handleChange}
                            value={!isFetchingGroups && filters?.groups}
                            label={MESSAGES.groupsCustom}
                            options={groups}
                            loading={isFetchingGroups}
                        />
                    )}
                    <Box id="ou-tree-input">
                        <OrgUnitTreeviewModal
                            titleMessage={MESSAGES.location}
                            onConfirm={orgUnit =>
                                handleChange(
                                    'location',
                                    orgUnit ? orgUnit.id : undefined,
                                )
                            }
                            initialSelection={initialOrgUnit}
                        />
                    </Box>
                    {params.tab === 'map' && (
                        <Box mt={2}>
                            <LocationLimit
                                keyValue="locationLimit"
                                onChange={handleChange}
                                value={filters.locationLimit}
                            />
                        </Box>
                    )}
                </Grid>
                <Grid item xs={12} sm={6} md={3}>
                    <DatesRange
                        xs={12}
                        sm={12}
                        md={12}
                        lg={12}
                        onChangeDate={handleChange}
                        labelFrom={MESSAGES.dateFrom}
                        labelTo={MESSAGES.dateTo}
                        dateFrom={filters.dateFrom}
                        dateTo={filters.dateTo}
                    />
                    {filters.location && (
                        <InputComponent
                            keyValue="location_type"
                            onChange={handleChange}
                            value={filters.location_type}
                            type="select"
                            options={locationTypeOptions}
                            label={MESSAGES.locationType}
                            clearable={false}
                        />
                    )}
                    {!hasFeatureFlag(
                        currentUser,
                        SHOW_BENEFICIARY_TYPES_IN_LIST_MENU,
                    ) && (
                        <InputComponent
                            type="select"
                            multi
                            disabled={isFetchingGroups}
                            keyValue="groups"
                            onChange={handleChange}
                            value={!isFetchingGroups && filters?.groups}
                            label={MESSAGES.groupsCustom}
                            options={groups}
                            loading={isFetchingGroups}
                        />
                    )}
                </Grid>
                <Grid item xs={12} sm={6} md={3}>
                    <Box mt={2}>
                        <UserAsyncSelect
                            keyValue="submitterId"
                            handleChange={handleChange}
                            filterUsers={filters.submitterId}
                            multi={false}
                            label={MESSAGES.submitter}
                            additionalFilters={{
                                teams: selectedTeam?.id,
                            }}
                        />
                    </Box>
                    {TeamsFilterOverride ? (
                        <TeamsFilterOverride
                            value={filters.submitterTeamId}
                            onChange={handleTeamChange}
                        />
                    ) : (
                        <InputComponent
                            keyValue="submitterTeamId"
                            onChange={handleTeamChange}
                            value={filters.submitterTeamId}
                            type="select"
                            label={MESSAGES.submitterTeam}
                            options={teamOptions}
                        />
                    )}
                </Grid>
            </Grid>

            <Box mt={-2}>
                <Grid container columnSpacing={2}>
                    <Grid item xs={12} sm={6}>
                        <EntitiesQueryBuilder
                            fieldsSearchJson={fieldsSearchJson}
                            handleChange={handleChange}
                        />
                    </Grid>
                    <Grid item xs={12} sm={6}>
                        <Box
                            mt={2}
                            display="flex"
                            justifyContent="flex-end"
                            alignItems="end"
                            flexDirection="column"
                        >
                            <InputComponent
                                keyValue="showDeleted"
                                type="checkbox"
                                withMarginTop={false}
                                value={filters.showDeleted === 'true'}
                                onChange={(key, value) =>
                                    handleChange(
                                        key,
                                        value ? 'true' : undefined,
                                    )
                                }
                                label={MESSAGES.showDeleted}
                            />
                            <Box mb={2}>
                                <Button
                                    data-test="search-button"
                                    disabled={!searchEnabled}
                                    variant="contained"
                                    color="primary"
                                    onClick={() => handleSearch()}
                                >
                                    <SearchIcon
                                        className={classes.buttonIcon}
                                    />
                                    {formatMessage(MESSAGES.search)}
                                </Button>
                            </Box>
                            {isSearchActive && (
                                <DownloadButtonsComponent
                                    csvUrl={`${apiUrl}&csv=true`}
                                    xlsxUrl={`${apiUrl}&xlsx=true`}
                                    disabled={isFetching}
                                />
                            )}
                        </Box>
                    </Grid>
                </Grid>
            </Box>
        </Box>
    );
};

export { Filters };

import React, {
    FunctionComponent,
    useCallback,
    useMemo,
    useState,
} from 'react';
import Box from '@mui/material/Box';
import { InputWithInfos, useSafeIntl } from 'bluesquare-components';
import DatesRange from 'Iaso/components/filters/DatesRange';
import InputComponent from 'Iaso/components/forms/InputComponent';
import { SearchButton } from 'Iaso/components/SearchButton';
import { useFilterState } from 'Iaso/hooks/useFilterState';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from './../messages';
import { useGetBeneficiaryOptions, useGetFacilityOptions } from './../requests';
import { Filters, Params } from './../types';
import { NoFutureDates } from './NoFutureDates';

type Props = {
    baseUrl: string;
    params: Params;
    withOutcomeFilters?: boolean;
};

// the url params are strings: so are the values of the options
const asStrings = (options?: { value: string | number; label: string }[]) =>
    (options ?? []).map(option => ({ ...option, value: `${option.value}` }));

const styles: SxStyles = {
    columns: {
        display: 'grid',
        gridTemplateColumns: {
            xs: '1fr',
            sm: 'repeat(2, minmax(0, 1fr))',
            md: 'repeat(4, minmax(0, 1fr))',
        },
        columnGap: 2,
    },
    column: {
        minWidth: 0,
    },
    searchButton: {
        display: 'flex',
        justifyContent: 'flex-end',
        mt: 2,
    },
};

export const BeneficiaryFilters: FunctionComponent<Props> = ({
    baseUrl,
    params,
    withOutcomeFilters = false,
}) => {
    const { formatMessage } = useSafeIntl();
    const filterState = useFilterState({ baseUrl, params });
    const { handleSearch, handleChange, filtersUpdated, setFilters } =
        filterState;
    const filters = filterState.filters as Filters;
    const [textSearchError, setTextSearchError] = useState<boolean>(false);
    const { data: options, isFetching } = useGetBeneficiaryOptions();
    const choices = useMemo(
        () => ({
            entityTypes: asStrings(options?.entity_types),
            categories: asStrings(options?.categories),
            programmes: asStrings(options?.programmes),
            orgUnitGroups: asStrings(options?.org_unit_groups),
        }),
        [options],
    );

    const homeVisits = useMemo(() => {
        const labels = new Map<string, string>();
        (options?.home_visits ?? []).forEach(homeVisit => {
            if (
                homeVisit.programme &&
                homeVisit.programme === filters.programme
            ) {
                labels.set(homeVisit.value, homeVisit.label);
            } else if (
                homeVisit.programme === null &&
                !labels.has(homeVisit.value)
            ) {
                labels.set(homeVisit.value, homeVisit.label);
            }
        });
        return Array.from(labels, ([value, label]) => ({ value, label }));
    }, [options, filters.programme]);
    // the referrals of the selected programme only, as configured by the API
    const referrals = useMemo(
        () =>
            asStrings(
                filters.programme
                    ? options?.referrals[filters.programme]
                    : undefined,
            ),
        [options, filters.programme],
    );

    const { data: facilityOptions, isFetching: isFetchingFacilities } =
        useGetFacilityOptions(filters.org_unit_group);
    const facilities = useMemo(
        () => asStrings(facilityOptions?.facilities),
        [facilityOptions],
    );

    const handleChangePartner = useCallback(
        (keyValue: string, value: unknown) =>
            setFilters({
                ...filters,
                [keyValue]: value ?? undefined,
                facility: undefined,
            }),
        [filters, setFilters],
    );

    const handleChangeProgramme = useCallback(
        (keyValue: string, value: unknown) => {
            const programme = (value ?? undefined) as string | undefined;
            const keepsHomeVisit = (options?.home_visits ?? []).some(
                homeVisit =>
                    homeVisit.value === filters.home_visit &&
                    (homeVisit.programme === null ||
                        homeVisit.programme === programme),
            );
            setFilters({
                ...filters,
                [keyValue]: programme,
                referral: undefined,
                home_visit: keepsHomeVisit ? filters.home_visit : undefined,
            });
        },
        [filters, setFilters, options],
    );

    const programmeInput = (
        <InputComponent
            type="select"
            keyValue="programme"
            onChange={handleChangeProgramme}
            value={filters.programme}
            label={MESSAGES.programme}
            options={choices.programmes}
            loading={isFetching}
        />
    );

    const categoryInput = (
        <InputComponent
            type="select"
            multi
            keyValue="category"
            onChange={handleChange}
            value={filters.category}
            label={MESSAGES.category}
            options={choices.categories}
            loading={isFetching}
        />
    );

    return (
        <Box sx={styles.columns}>
            <Box sx={styles.column}>
                <InputComponent
                    keyValue="search"
                    onChange={handleChange}
                    value={filters.search}
                    type="search"
                    label={MESSAGES.search}
                    onEnterPressed={handleSearch}
                    onErrorChange={setTextSearchError}
                    blockForbiddenChars
                />
                <InputComponent
                    type="select"
                    keyValue="entity_type"
                    onChange={handleChange}
                    value={filters.entity_type}
                    label={MESSAGES.entityType}
                    options={choices.entityTypes}
                    loading={isFetching}
                />
                {withOutcomeFilters && categoryInput}
            </Box>
            <Box sx={styles.column}>
                <InputWithInfos
                    infos={formatMessage(MESSAGES.cooperationPartnerTooltip)}
                >
                    <InputComponent
                        type="select"
                        keyValue="org_unit_group"
                        onChange={handleChangePartner}
                        value={filters.org_unit_group}
                        label={MESSAGES.cooperationPartner}
                        options={choices.orgUnitGroups}
                        loading={isFetching}
                    />
                </InputWithInfos>
                <InputWithInfos
                    infos={formatMessage(
                        MESSAGES.integratedNutritionFacilityTooltip,
                    )}
                >
                    <InputComponent
                        type="select"
                        keyValue="facility"
                        onChange={handleChange}
                        value={filters.facility}
                        label={MESSAGES.integratedNutritionFacility}
                        options={facilities}
                        loading={isFetchingFacilities}
                        disabled={!filters.org_unit_group}
                    />
                </InputWithInfos>
                {withOutcomeFilters && (
                    <InputWithInfos
                        infos={formatMessage(MESSAGES.homeVisitTooltip)}
                    >
                        <InputComponent
                            type="select"
                            keyValue="home_visit"
                            onChange={handleChange}
                            value={filters.home_visit}
                            label={MESSAGES.homeVisit}
                            options={homeVisits}
                            loading={isFetching}
                        />
                    </InputWithInfos>
                )}
            </Box>
            <Box sx={styles.column}>
                {withOutcomeFilters ? (
                    <InputWithInfos
                        infos={formatMessage(MESSAGES.programmeTooltip)}
                    >
                        {programmeInput}
                    </InputWithInfos>
                ) : (
                    programmeInput
                )}
                {withOutcomeFilters && (
                    <InputWithInfos
                        infos={formatMessage(MESSAGES.referralTooltip)}
                    >
                        <InputComponent
                            type="select"
                            keyValue="referral"
                            onChange={handleChange}
                            value={filters.referral}
                            label={MESSAGES.referral}
                            options={referrals}
                            loading={isFetching}
                            disabled={referrals.length === 0}
                        />
                    </InputWithInfos>
                )}
                {!withOutcomeFilters && categoryInput}
            </Box>
            <Box sx={styles.column}>
                <InputWithInfos
                    infos={formatMessage(MESSAGES.visitDateTooltip)}
                >
                    <NoFutureDates>
                        <DatesRange
                            xs={12}
                            sm={12}
                            md={12}
                            lg={12}
                            keyDateFrom="visit_date_after"
                            keyDateTo="visit_date_before"
                            onChangeDate={handleChange}
                            dateFrom={filters.visit_date_after}
                            dateTo={filters.visit_date_before}
                            labelFrom={MESSAGES.visitDateFrom}
                            labelTo={MESSAGES.visitDateTo}
                        />
                    </NoFutureDates>
                </InputWithInfos>
                <Box sx={styles.searchButton}>
                    <SearchButton
                        disabled={textSearchError || !filtersUpdated}
                        onSearch={handleSearch}
                    />
                </Box>
            </Box>
        </Box>
    );
};

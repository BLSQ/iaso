import React, { FunctionComponent, useMemo, useState } from 'react';
import AccountTree from '@mui/icons-material/AccountTree';
import OpenInNew from '@mui/icons-material/OpenInNew';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Divider from '@mui/material/Divider/Divider';
import Paper from '@mui/material/Paper/Paper';
import Typography from '@mui/material/Typography/Typography';
import {
    LoadingSpinner,
    makeRedirectionUrl,
    TableToolbar,
    useSafeIntl,
} from 'bluesquare-components';
import { Link as RouterLink } from 'react-router-dom';
import { DisplayIfUserHasPerm } from 'Iaso/components/DisplayIfUserHasPerm';
import { MainWrapper } from 'Iaso/components/MainWrapper';
import { TableWithDeepLink } from 'Iaso/components/tables/TableWithDeepLink';
import { baseUrls } from 'Iaso/constants/urls';
import { useParamsObject } from 'Iaso/routing/hooks/useParamsObject';
import { SxStyles } from 'Iaso/types/general';
import { SUBMISSIONS, SUBMISSIONS_UPDATE } from 'Iaso/utils/permissions';
import {
    DownloadMenuButton,
    useDownloadOption,
} from '../../components/DownloadMenuButton';
import TopBar from '../../components/nav/TopBarComponent';
import { useGetFormsDropdownOptions } from '../forms/hooks/useGetFormsDropdownOptions';
import { useGetOrgUnit } from '../orgUnits/components/TreeView/requests';
import { useGetOrgUnitTypesDropdownOptions } from '../orgUnits/orgUnitTypes/hooks/useGetOrgUnitTypesDropdownOptions';
import { useFormatPeriod } from '../periods/utils';
import { DeadlineBanner } from './components/DeadlineBanner';
import { EmptyState } from './components/EmptyState';
import { OrgUnitPath } from './components/OrgUnitPath';
import { PromptnessFilters } from './components/PromptnessFilters';
import {
    RequiredFilterStep,
    RequiredFilterStepStatus,
} from './components/RequiredFilterStepRow';
import { TotalsCards } from './components/TotalsCards';
import { DEFAULT_PAGE_SIZE, ORG_UNIT_FIELDS } from './constants';
import {
    canComputePromptness,
    getPromptnessCsvUrl,
    useGetPromptnessStats,
    useGetPromptnessSummary,
} from './hooks/api/usePromptnessStats';
import { usePromptnessColumns } from './hooks/usePromptnessColumns';
import MESSAGES from './messages';
import { PromptnessRouterParams } from './types';
import { getDefaultOrder } from './utils';

const baseUrl = baseUrls.promptness;

const FORM_EXTRA_FIELDS = [
    'period_type',
    'promptness_grace_period_days',
    'org_unit_types',
    'org_unit_type_ids',
    'org_unit_group_ids',
    'project_ids',
];

const styles: SxStyles = {
    root: {
        backgroundColor: theme => theme.palette.primary.background,
        p: 4,
    },
    filters: {
        p: 2,
    },
    totals: {
        mt: 2,
        p: 2,
    },
    totalsHeader: {
        display: 'flex',
        alignItems: 'flex-start',
        gap: 1,
    },
    totalsIcon: {
        color: 'text.secondary',
        fontSize: 18,
        // Optically align the icon with the first line of text.
        mt: '1px',
        flexShrink: 0,
    },
    totalsContent: {
        display: 'flex',
        flexDirection: 'column',
        flex: 1,
        minWidth: 0,
    },
    totalsTitle: {
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: 1,
        mb: 1,
        color: 'text.secondary',
    },
    tableHeader: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        px: 2,
        py: 1.5,
    },
};

export const Promptness: FunctionComponent = () => {
    const params = useParamsObject(baseUrl) as PromptnessRouterParams;
    const { formatMessage } = useSafeIntl();
    const formatPeriod = useFormatPeriod();

    const { data: forms, isFetching: isFetchingForms } =
        useGetFormsDropdownOptions({ extraFields: FORM_EXTRA_FIELDS });
    // The promptness can only be computed for forms with a period type
    const formsWithPeriod = useMemo(
        () => forms?.filter(form => Boolean(form.original.period_type)),
        [forms],
    );
    const selectedForm = formsWithPeriod?.find(
        form => `${form.value}` === params.formId,
    )?.original;

    // The org unit whose figures are displayed: the parent org unit of the filters, or one drilled down below it
    const currentOrgUnitId = params.orgUnitId ?? params.parentId;
    const { data: currentOrgUnit } = useGetOrgUnit(
        currentOrgUnitId,
        ORG_UNIT_FIELDS,
    );
    const { data: orgUnitTypes } = useGetOrgUnitTypesDropdownOptions();
    const orgUnitTypeNames = useMemo(
        () =>
            Object.fromEntries(
                (orgUnitTypes ?? []).map(type => [type.value, type.label]),
            ),
        [orgUnitTypes],
    );

    const canCompute = canComputePromptness(params, selectedForm);
    const { data: summary, isFetching: isFetchingSummary } =
        useGetPromptnessSummary(params, canCompute);
    const { data: stats, isFetching: isFetchingStats } = useGetPromptnessStats(
        params,
        canCompute,
    );
    const columns = usePromptnessColumns(params, orgUnitTypeNames);
    const defaultOrder = getDefaultOrder(params.status);

    const currentOrgUnitName = currentOrgUnit?.name ?? '';
    const periodLabel = formatPeriod(params.period);
    const submissionsUrl = selectedForm?.period_type
        ? makeRedirectionUrl(baseUrls.instances, {
              formIds: params.formId,
              periodType: selectedForm.period_type,
              startPeriod: params.period,
              endPeriod: params.period,
              levels: currentOrgUnitId,
              tab: 'list',
              isSearchActive: 'true',
          })
        : undefined;
    const downloadOption = useDownloadOption();
    const [isDrawerOpen, setIsDrawerOpen] = useState(false);

    // Progress of the required filters, displayed until the promptness can be computed
    const requiredSteps: RequiredFilterStep[] = useMemo(() => {
        const formHasGracePeriod =
            typeof selectedForm?.promptness_grace_period_days === 'number';
        const getFormStatus = (): RequiredFilterStepStatus => {
            if (!selectedForm) return 'required';
            return formHasGracePeriod ? 'done' : 'error';
        };
        return [
            {
                key: 'formId',
                label: formatMessage(MESSAGES.form),
                status: getFormStatus(),
                description: selectedForm
                    ? (selectedForm.name ?? '')
                    : formatMessage(MESSAGES.formNotSelected),
                error:
                    selectedForm && !formHasGracePeriod
                        ? formatMessage(MESSAGES.formNoGracePeriod)
                        : undefined,
            },
            {
                key: 'period',
                label: formatMessage(MESSAGES.period),
                // The period defaults to the current one of the form period type
                status: selectedForm ? 'done' : 'waiting',
                description: selectedForm
                    ? periodLabel
                    : formatMessage(MESSAGES.selectFormFirst),
            },
            {
                key: 'parentId',
                label: formatMessage(MESSAGES.parent),
                status: params.parentId ? 'done' : 'required',
                description: params.parentId
                    ? (currentOrgUnit?.name ?? '')
                    : formatMessage(MESSAGES.parentNotSelected),
            },
        ];
    }, [
        selectedForm,
        params.parentId,
        periodLabel,
        currentOrgUnit?.name,
        formatMessage,
    ]);

    const resetPageToOne = JSON.stringify([
        params.formId,
        params.period,
        params.parentId,
        params.orgUnitId,
        params.orgUnitTypeIds,
        params.status,
    ]);

    return (
        <>
            <TopBar
                title={formatMessage(MESSAGES.promptness)}
                displayBackButton={false}
            />
            <MainWrapper sx={styles.root}>
                <PromptnessFilters
                    // Reset the filters state when drilling down from the table
                    key={currentOrgUnitId}
                    orgUnitId={currentOrgUnitId}
                    params={params}
                    forms={formsWithPeriod}
                    isFetchingForms={isFetchingForms}
                    isDrawerOpen={isDrawerOpen}
                    setIsDrawerOpen={setIsDrawerOpen}
                />
                {params.formId && !canCompute && isFetchingForms && (
                    <LoadingSpinner />
                )}
                {!canCompute && !(params.formId && isFetchingForms) && (
                    <EmptyState
                        steps={requiredSteps}
                        onAddFilters={() => setIsDrawerOpen(true)}
                    />
                )}

                {canCompute && (
                    <Box mt={2} position="relative">
                        {isFetchingSummary && <LoadingSpinner absolute />}
                        {summary && (
                            <>
                                <DeadlineBanner
                                    period={summary.period}
                                    periodLabel={periodLabel}
                                    form={selectedForm}
                                />
                                <Paper sx={styles.totals}>
                                    <Box sx={styles.totalsHeader}>
                                        <AccountTree sx={styles.totalsIcon} />
                                        <Box sx={styles.totalsContent}>
                                            <Box sx={styles.totalsTitle}>
                                                <Typography variant="body2">
                                                    {formatMessage(
                                                        MESSAGES.totalsFor,
                                                    )}
                                                </Typography>
                                                <OrgUnitPath
                                                    orgUnit={currentOrgUnit}
                                                    rootId={params.parentId}
                                                />
                                                <Typography variant="body2">
                                                    {`· ${periodLabel}`}
                                                </Typography>
                                            </Box>
                                            <TotalsCards
                                                totals={summary.totals}
                                                orgUnitName={currentOrgUnitName}
                                            />
                                        </Box>
                                    </Box>
                                </Paper>
                            </>
                        )}
                        <Paper sx={{ mt: 2 }}>
                            <Box sx={styles.tableHeader}>
                                <Typography variant="h6">
                                    {formatMessage(MESSAGES.orgUnitsIn, {
                                        orgUnit: currentOrgUnitName,
                                    })}
                                </Typography>
                                {submissionsUrl && (
                                    <DisplayIfUserHasPerm
                                        permissions={[
                                            SUBMISSIONS,
                                            SUBMISSIONS_UPDATE,
                                        ]}
                                    >
                                        <Button
                                            size="small"
                                            color="primary"
                                            startIcon={<OpenInNew />}
                                            component={RouterLink}
                                            to={submissionsUrl}
                                        >
                                            {formatMessage(
                                                MESSAGES.openSubmissions,
                                            )}
                                        </Button>
                                    </DisplayIfUserHasPerm>
                                )}
                            </Box>
                            <Divider />
                            <TableToolbar
                                count={stats?.count}
                                download={
                                    <DownloadMenuButton
                                        buttonType="icon"
                                        options={[
                                            downloadOption(
                                                'csv',
                                                getPromptnessCsvUrl(params),
                                            ),
                                        ]}
                                        disabled={
                                            isFetchingStats ||
                                            !stats?.results?.length
                                        }
                                    />
                                }
                            />
                            <TableWithDeepLink
                                data={stats?.results ?? []}
                                pages={stats?.pages ?? 1}
                                count={stats?.count ?? 0}
                                defaultSorted={[
                                    {
                                        id: defaultOrder.replace('-', ''),
                                        desc: defaultOrder.startsWith('-'),
                                    },
                                ]}
                                columns={columns}
                                baseUrl={baseUrl}
                                params={params}
                                extraProps={{
                                    loading: isFetchingStats,
                                    defaultPageSize: DEFAULT_PAGE_SIZE,
                                }}
                                elevation={0}
                                showCount={false}
                                resetPageToOne={resetPageToOne}
                            />
                        </Paper>
                    </Box>
                )}
            </MainWrapper>
        </>
    );
};

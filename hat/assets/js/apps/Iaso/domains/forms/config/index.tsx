import React, { useMemo } from 'react';
import Box from '@mui/material/Box/Box';
import {
    Column,
    formatThousand,
    IconButton,
    Setting,
    useSafeIntl,
} from 'bluesquare-components';
import { PeriodTypeCell } from 'Iaso/components/Cells/PeriodTypeCell';
import { UserCell } from 'Iaso/components/Cells/UserCell';
import { DateTimeCell } from '../../../components/Cells/DateTimeCell';
import { YesNoCell } from '../../../components/Cells/YesNoCell';
import { baseUrls } from '../../../constants/urls';
import { useCurrentUser } from '../../../utils/usersUtils';
import { useGetOrgUnitTypeChips } from '../../orgUnits/orgUnitTypes/hooks/useGetOrgUnitTypeChips';
import { useFormatPeriod } from '../../periods/utils';
import { useGetProjectChips } from '../../projects/hooks/useGetProjectChips';
import { userHasAccessToModule } from '../../users/utils';
import { FormActions } from '../components/FormActions';
import FormVersionsDialog from '../components/FormVersionsDialogComponent';
import { useDeleteForm } from '../hooks/useDeleteForm';
import MESSAGES from '../messages';
import { DEADLINE_DATE_FORMAT, PeriodDeadline } from '../promptnessDeadlines';
import { Form, FormsParams } from '../types/forms';

export const baseUrl = baseUrls.forms;

type FormVersionsTableColumnsProps = {
    formId: string;
    periodType: string;
};

export const useFormVersionsTableColumns = ({
    formId,
    periodType,
}: FormVersionsTableColumnsProps): Column[] => {
    const { formatMessage } = useSafeIntl();
    return useMemo(
        () => [
            {
                Header: formatMessage(MESSAGES.version),
                accessor: 'version_id',
            },
            {
                Header: formatMessage(MESSAGES.startPeriod),
                accessor: 'start_period',
            },
            {
                Header: formatMessage(MESSAGES.endPeriod),
                accessor: 'end_period',
            },
            {
                Header: formatMessage(MESSAGES.created_by),
                id: 'created_by__username',
                accessor: 'created_by',
                Cell: UserCell,
            },
            {
                Header: formatMessage(MESSAGES.created_at),
                id: 'created_at',
                accessor: 'created_at',
                Cell: DateTimeCell,
            },
            {
                Header: formatMessage(MESSAGES.updated_by),
                id: 'updated_by__username',
                accessor: 'updated_by',
                Cell: UserCell,
            },
            {
                Header: formatMessage(MESSAGES.updated_at),
                id: 'updated_at',
                accessor: 'updated_at',
                Cell: DateTimeCell,
            },
            {
                Header: formatMessage(MESSAGES.actions),
                accessor: 'actions',
                sortable: false,
                Cell: settings => {
                    return (
                        <section>
                            {settings.row.original.xls_file && (
                                <IconButton
                                    url={settings.row.original.xls_file}
                                    download
                                    icon="xls"
                                    tooltipMessage={MESSAGES.xls_form_file}
                                    reloadDocument
                                />
                            )}
                            <FormVersionsDialog
                                renderTrigger={({ openDialog }) => (
                                    <IconButton
                                        onClick={openDialog}
                                        icon="edit"
                                        tooltipMessage={MESSAGES.edit}
                                    />
                                )}
                                formVersion={settings.row.original}
                                periodType={periodType}
                                formId={parseInt(formId, 10)}
                                titleMessage={{
                                    ...MESSAGES.updateFormVersion,
                                    values: {
                                        version_id:
                                            settings.row.original.version_id,
                                    },
                                }}
                                key={settings.row.original.updated_at}
                            />
                        </section>
                    );
                },
            },
        ],
        [formId, formatMessage, periodType],
    );
};

type FormsTableColumnsProps = {
    orgUnitId: string;
    onlyDeleted: boolean;
    showDeleted: boolean;
    params: FormsParams;
    count: number;
};

export const shouldShowDeletedColumn = (
    onlyDeleted: boolean,
    showDeleted: boolean,
): boolean => onlyDeleted || showDeleted;

export const useFormsTableColumns = ({
    orgUnitId,
    onlyDeleted,
    showDeleted,
    params,
    count,
}: FormsTableColumnsProps): Column[] => {
    const user = useCurrentUser();
    const hasDhis2Module = userHasAccessToModule('DHIS2_MAPPING', user);

    const { formatMessage } = useSafeIntl();

    const { mutateAsync: deleteForm } = useDeleteForm({ params, count });
    const getProjectChips = useGetProjectChips();
    const getOrgUnitTypeChips = useGetOrgUnitTypeChips();

    return useMemo(() => {
        const cols: Column[] = [
            {
                Header: formatMessage(MESSAGES.projects),
                id: 'projects',
                accessor: 'projects',
                Cell: ({ row: { original } }: Setting<Form>) =>
                    getProjectChips(original.projects),
            },
            {
                Header: formatMessage(MESSAGES.name),
                id: 'name',
                accessor: 'name',
                align: 'left' as const,
            },
            {
                Header: formatMessage(MESSAGES.created_at),
                id: 'created_at',
                accessor: 'created_at',
                Cell: DateTimeCell,
            },
            {
                Header: formatMessage(MESSAGES.updated_at),
                accessor: 'updated_at',
                id: 'updated_at',
                Cell: DateTimeCell,
            },
            {
                Header: formatMessage(MESSAGES.instance_updated_at),
                accessor: 'instance_updated_at',
                id: 'instance_updated_at',
                Cell: DateTimeCell,
            },
            {
                Header: formatMessage(MESSAGES.type),
                sortable: false,
                accessor: 'org_unit_types',
                id: 'org_unit_types',
                Cell: ({ row: { original } }: Setting<Form>) =>
                    getOrgUnitTypeChips(original.org_unit_types),
            },
            {
                Header: formatMessage(MESSAGES.orgUnitsGroups),
                sortable: false,
                accessor: 'org_unit_groups',
                id: 'org_unit_groups',
                Cell: settings =>
                    settings.row.original.org_unit_groups
                        ?.map((g: { name: string }) => g.name)
                        ?.join(', '),
            },
            {
                Header: formatMessage(MESSAGES.instances_count),
                id: 'instances_count',
                accessor: 'instances_count',
                Cell: settings => formatThousand(settings.value),
            },
            {
                Header: formatMessage(MESSAGES.periodType),
                id: 'period_type',
                accessor: 'period_type',
                Cell: PeriodTypeCell,
            },
            {
                Header: formatMessage(MESSAGES.singlePerPeriod),
                id: 'single_per_period',
                accessor: 'single_per_period',
                Cell: YesNoCell,
            },
            {
                Header: formatMessage(MESSAGES.actions),
                resizable: false,
                sortable: false,
                width: 100,
                id: 'actions',
                accessor: 'actions',
                Cell: settings => {
                    return (
                        <FormActions
                            settings={settings}
                            orgUnitId={orgUnitId}
                            baseUrls={baseUrls}
                            onlyDeleted={onlyDeleted}
                            showDeleted={showDeleted}
                            hasDhis2Module={hasDhis2Module}
                            deleteForm={deleteForm}
                        />
                    );
                },
            },
        ];
        if (shouldShowDeletedColumn(onlyDeleted, showDeleted)) {
            cols.splice(1, 0, {
                Header: formatMessage(MESSAGES.deleted_at),
                id: 'deleted_at',
                accessor: 'deleted_at',
                Cell: DateTimeCell,
            });
        }
        return cols;
    }, [
        formatMessage,
        onlyDeleted,
        showDeleted,
        orgUnitId,
        hasDhis2Module,
        deleteForm,
        getProjectChips,
        getOrgUnitTypeChips,
    ]);
};

export const requiredFields = [
    {
        type: 'string',
        key: 'name',
    },
    {
        type: 'array',
        key: 'project_ids',
    },
    {
        type: 'string',
        key: 'periods_before_allowed',
    },
    {
        type: 'string',
        key: 'periods_after_allowed',
    },
    {
        type: 'boolean',
        key: 'single_per_period',
    },
];

export const useDeadlinesTableColumns = (): Column[] => {
    const { formatMessage } = useSafeIntl();
    const formatPeriod = useFormatPeriod();
    return useMemo(() => {
        const formatDate =
            (key: 'end' | 'onTimeUntil' | 'lateFrom') =>
            ({ row: { original } }: Setting<PeriodDeadline>) =>
                original[key].format(DEADLINE_DATE_FORMAT);
        return [
            {
                Header: formatMessage(MESSAGES.period),
                id: 'period',
                sortable: false,
                Cell: ({ row: { original } }: Setting<PeriodDeadline>) =>
                    formatPeriod(original.period),
            },
            {
                Header: formatMessage(MESSAGES.periodEnd),
                id: 'end',
                sortable: false,
                Cell: (settings: Setting<PeriodDeadline>) => (
                    <Box component="span" color="text.secondary">
                        {formatDate('end')(settings)}
                    </Box>
                ),
            },
            {
                Header: formatMessage(MESSAGES.onTimeUntil),
                id: 'onTimeUntil',
                sortable: false,
                Cell: formatDate('onTimeUntil'),
            },
            {
                Header: formatMessage(MESSAGES.lateFrom),
                id: 'lateFrom',
                sortable: false,
                Cell: formatDate('lateFrom'),
            },
        ];
    }, [formatMessage, formatPeriod]);
};

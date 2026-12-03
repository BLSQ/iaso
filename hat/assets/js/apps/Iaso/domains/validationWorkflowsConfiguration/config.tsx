import React, { useCallback, useMemo } from 'react';
import { Column, Setting, useSafeIntl } from 'bluesquare-components';

import { useApiValidationWorkflowsDestroy } from 'Iaso/api/validationWorkflows/endpoints/validation-workflows/validation-workflows';

import { useDeleteTableRow } from 'Iaso/components/tables/TableWithDeepLink';
import { baseUrls } from 'Iaso/constants/urls';
import { userHasOneOfPermissions } from 'Iaso/domains/users/utils';
import { VALIDATION_WORKFLOWS } from 'Iaso/utils/permissions';
import { useCurrentUser } from 'Iaso/utils/usersUtils';
import { ValidationWorkflowList } from '../../api/validationWorkflows/models/validationWorkflowList.zod';
import { WorkflowActions } from './components/WorkflowActions';
import {
    WorkflowLastUpdatedCell,
    WorkflowNameCell,
    WorkflowStepsCell,
} from './components/WorkflowListCells';
import MESSAGES from './messages';

type WorkflowRow = Setting<ValidationWorkflowList>;

type WorkflowsTableColumnsArgs = {
    // Url params with the defaults applied: used to go back one page when the last row of a page is deleted
    params: Record<string, any>;
    count: number;
};

export const useWorkflowsTableColumns = ({
    params,
    count,
}: WorkflowsTableColumnsArgs): Column[] => {
    const { formatMessage } = useSafeIntl();
    const user = useCurrentUser();
    // A boolean rather than the user object, so the columns are not rebuilt when the user is refetched
    const canEdit = userHasOneOfPermissions([VALIDATION_WORKFLOWS], user);
    const onDeleteSuccess = useDeleteTableRow({
        params,
        count,
        baseUrl: baseUrls.validationWorkflowsConfiguration,
    });
    const { mutate: deleteWorkflow } = useApiValidationWorkflowsDestroy({
        mutation: {
            onSuccess: onDeleteSuccess,
            // Without it, the default "Saved successfully" message is shown
            meta: { snackSuccessMessage: MESSAGES.deleteSuccess },
        },
    });
    const handleDelete = useCallback(
        (slug: string) => deleteWorkflow({ slug }),
        [deleteWorkflow],
    );

    return useMemo(() => {
        const cols: Column[] = [
            {
                Header: formatMessage(MESSAGES.workflow),
                id: 'name',
                accessor: 'name',
                align: 'left',
                sortable: true,
                Cell: ({ row }: WorkflowRow) => (
                    <WorkflowNameCell workflow={row.original} />
                ),
            },
            {
                Header: formatMessage(MESSAGES.stepsColumn),
                id: 'steps',
                accessor: 'steps',
                align: 'left',
                sortable: false,
                Cell: ({ row }: WorkflowRow) => (
                    <WorkflowStepsCell workflow={row.original} />
                ),
            },
            {
                Header: formatMessage(MESSAGES.lastUpdated),
                id: 'updated_at',
                accessor: 'updated_at',
                align: 'left',
                sortable: true,
                Cell: ({ row }: WorkflowRow) => (
                    <WorkflowLastUpdatedCell workflow={row.original} />
                ),
            },
        ];
        if (canEdit) {
            cols.push({
                Header: formatMessage(MESSAGES.actions),
                id: 'actions',
                accessor: 'actions',
                align: 'center',
                sortable: false,
                Cell: ({ row }: WorkflowRow) => (
                    <WorkflowActions
                        workflow={row.original}
                        onDelete={handleDelete}
                    />
                ),
            });
        }
        return cols;
    }, [formatMessage, canEdit, handleDelete]);
};

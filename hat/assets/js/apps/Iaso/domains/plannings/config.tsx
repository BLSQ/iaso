import React, { useMemo } from 'react';
import { Column, Setting, useSafeIntl } from 'bluesquare-components';

import { ProjectChip } from '../projects/components/ProjectChip';
import { TeamChip } from '../teams/components/TeamChip';
import { PlanningListActions } from './components/list/PlanningListActions';
import { DeprecatedPlanningChip } from './components/shared/DeprecatedPlanningChip';
import { PlanningStatusChip } from './components/shared/PlanningStatusChip';
import { useDeletePlanning } from './hooks/requests/useDeletePlanning';
import MESSAGES from './messages';
import { Planning } from './types';

export const usePlanningColumns = (params: any, count: number): Column[] => {
    const { formatMessage } = useSafeIntl();
    const { mutateAsync: deletePlanning } = useDeletePlanning({
        params,
        count,
    });
    return useMemo<Column[]>(
        () => [
            {
                Header: 'Id',
                accessor: 'id',
                width: 80,
            },
            {
                Header: formatMessage(MESSAGES.name),
                accessor: 'name',
                id: 'name',
            },
            {
                Header: formatMessage(MESSAGES.project),
                accessor: 'project__name',
                id: 'project__name',
                Cell: (settings: Setting<Planning>) =>
                    settings.row.original.project_details ? (
                        <ProjectChip
                            project={settings.row.original.project_details}
                        />
                    ) : (
                        ''
                    ),
            },
            {
                Header: formatMessage(MESSAGES.orgUnit),
                accessor: 'org_unit__name',
                id: 'org_unit__name',
                Cell: (settings: Setting<Planning>) =>
                    settings.row.original.org_unit_details?.name ?? '',
            },
            {
                Header: formatMessage(MESSAGES.startDate),
                accessor: 'started_at',
                id: 'started_at',
            },
            {
                Header: formatMessage(MESSAGES.endDate),
                accessor: 'ended_at',
                id: 'ended_at',
            },
            {
                Header: formatMessage(MESSAGES.team),
                accessor: 'team',
                id: 'team',
                Cell: (settings: Setting<Planning>) =>
                    settings.row.original.team_details ? (
                        <TeamChip team={settings.row.original.team_details} />
                    ) : (
                        ''
                    ),
            },
            {
                Header: formatMessage(MESSAGES.status),
                accessor: 'status',
                id: 'status',
                Cell: (settings: Setting<Planning>) =>
                    settings.row.original.deprecated ? (
                        <DeprecatedPlanningChip />
                    ) : (
                        <PlanningStatusChip
                            status={settings.row.original.status ?? 'draft'}
                        />
                    ),
            },
            {
                Header: formatMessage(MESSAGES.actions),
                accessor: 'actions',
                resizable: false,
                sortable: false,
                Cell: (settings: Setting<Planning>) => (
                    <PlanningListActions
                        {...settings}
                        deletePlanning={deletePlanning}
                    />
                ),
            },
        ],
        [formatMessage, deletePlanning],
    );
};

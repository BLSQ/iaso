import React, { CSSProperties, ReactElement, ReactNode, useMemo } from 'react';
import {
    Column,
    Setting,
    textPlaceholder,
    useSafeIntl,
} from 'bluesquare-components';

import { DateTimeCell } from 'Iaso/components/Cells/DateTimeCell';
import { EllipsisText } from 'Iaso/components/EllipsisText';
import { PredefinedFilterActions } from 'Iaso/domains/forms/components/PredefinedFilterActions';
import { useDeletePredefinedFilter } from 'Iaso/domains/forms/hooks/useDeletePredefinedFilter';
import {
    FormParams,
    FormPredefinedFilter,
} from 'Iaso/domains/forms/types/forms';
import MESSAGES from '../messages';

const EllipsisCell = ({ value }: { value?: string | null }) => (
    <EllipsisText text={value || textPlaceholder} />
);

const PREDEFINED_FILTERS_CELL_STYLES: Record<string, CSSProperties> = {
    name: { maxWidth: 0 },
    short_name: { maxWidth: 0 },
    json_logic: { width: '40%' },
    created_at: { width: 1 },
    updated_at: { width: 1 },
};

export const getPredefinedFiltersCellProps = (cell: {
    column: { id: string };
}): Record<string, any> => {
    const style = PREDEFINED_FILTERS_CELL_STYLES[cell.column.id];
    return style ? { style } : {};
};

export const useGetMainColumns = (
    getHumanReadableJsonLogic: (
        logic: Record<string, string>,
    ) => string | ReactNode,
): Column[] => {
    const { formatMessage } = useSafeIntl();
    return useMemo(
        () => [
            {
                Header: formatMessage(MESSAGES.name),
                accessor: 'name',
                Cell: EllipsisCell,
            },
            {
                Header: formatMessage(MESSAGES.short_name),
                accessor: 'short_name',
                Cell: EllipsisCell,
            },
            {
                Header: formatMessage(MESSAGES.json_logic),
                sortable: false,
                accessor: 'json_logic',
                Cell: jsonLogic => {
                    return <>{getHumanReadableJsonLogic(jsonLogic.value)}</>;
                },
            },
            {
                Header: formatMessage(MESSAGES.created_at),
                accessor: 'created_at',
                Cell: DateTimeCell,
            },
            {
                Header: formatMessage(MESSAGES.updated_at),
                accessor: 'updated_at',
                Cell: DateTimeCell,
            },
        ],
        [formatMessage, getHumanReadableJsonLogic],
    );
};

export const useGetActionColumns = (
    save: (filter: FormPredefinedFilter) => void,
    isSaving: boolean,
    params: FormParams,
    count: number,
) => {
    const { formatMessage } = useSafeIntl();

    const { mutateAsync: deletePredefinedFilter } = useDeletePredefinedFilter(
        params,
        count,
    );
    return useMemo(
        () => [
            {
                Header: formatMessage(MESSAGES.actions),
                accessor: 'actions',
                sortable: false,
                Cell: (
                    settings: Setting<FormPredefinedFilter>,
                ): ReactElement => (
                    <PredefinedFilterActions
                        predefinedFilter={settings.row.original}
                        formId={Number(params.formId)}
                        save={save}
                        isSaving={isSaving}
                        onDelete={deletePredefinedFilter}
                    />
                ),
            },
        ],
        [deletePredefinedFilter, formatMessage, isSaving, params.formId, save],
    );
};

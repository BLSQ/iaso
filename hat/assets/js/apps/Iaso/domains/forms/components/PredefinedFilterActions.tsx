import React, { FunctionComponent, useMemo, useState } from 'react';
import Delete from '@mui/icons-material/Delete';
import Settings from '@mui/icons-material/Settings';
import { ActionsCell, TableAction } from 'bluesquare-components';
import DeleteDialog from '../../../components/dialogs/DeleteDialogComponent';
import MESSAGES from '../messages';
import { FormPredefinedFilter } from '../types/forms';
import { EditPredefinedFilterModal, NoTrigger } from './PredefinedFilterModal';

type Props = {
    predefinedFilter: FormPredefinedFilter;
    formId: number;
    save: (filter: FormPredefinedFilter) => void;
    isSaving: boolean;
    onDelete: (id: number) => void;
};

export const PredefinedFilterActions: FunctionComponent<Props> = ({
    predefinedFilter,
    formId,
    save,
    isSaving,
    onDelete,
}) => {
    const [editDialogKey, setEditDialogKey] = useState(0);
    const [deleteDialogKey, setDeleteDialogKey] = useState(0);

    const actions: TableAction[] = useMemo(
        () => [
            {
                key: 'edit',
                label: MESSAGES.edit,
                icon: <Settings />,
                onClick: () => setEditDialogKey(key => key + 1),
            },
            {
                key: 'delete',
                label: MESSAGES.delete,
                icon: <Delete />,
                menu: true,
                onClick: () => setDeleteDialogKey(key => key + 1),
            },
        ],
        [],
    );

    return (
        <>
            <ActionsCell actions={actions} />
            {editDialogKey > 0 && (
                <EditPredefinedFilterModal
                    key={editDialogKey}
                    defaultOpen
                    save={save}
                    isSaving={isSaving}
                    form_id={formId}
                    id={predefinedFilter.id}
                    predefinedFilter={predefinedFilter}
                />
            )}
            {deleteDialogKey > 0 && (
                <DeleteDialog
                    key={deleteDialogKey}
                    defaultOpen
                    Trigger={NoTrigger}
                    titleMessage={{
                        ...MESSAGES.deletePredefinedFilter,
                        values: { name: predefinedFilter.name },
                    }}
                    message={{
                        ...MESSAGES.deleteWarning,
                        values: { name: predefinedFilter.name },
                    }}
                    onConfirm={() => onDelete(predefinedFilter.id)}
                />
            )}
        </>
    );
};

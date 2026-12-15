import React, {
    FunctionComponent,
    useCallback,
    useMemo,
    useState,
} from 'react';
import Delete from '@mui/icons-material/Delete';
import Edit from '@mui/icons-material/Edit';
import FileCopy from '@mui/icons-material/FileCopy';
import Typography from '@mui/material/Typography/Typography';
import {
    ActionsCell,
    ConfirmCancelModal,
    TableAction,
    useRedirectTo,
    useSafeIntl,
} from 'bluesquare-components';
import { useApiValidationWorkflowsDuplicateCreate } from 'Iaso/api/validationWorkflows/endpoints/validation-workflows/validation-workflows';
import { ValidationWorkflowList } from 'Iaso/api/validationWorkflows/models/validationWorkflowList.zod';
import DeleteDialog from 'Iaso/components/dialogs/DeleteDialogComponent';
import { baseUrls } from 'Iaso/constants/urls';
import MESSAGES from '../messages';

type Props = {
    workflow: ValidationWorkflowList;
    onDelete: (slug: string) => void;
};

// The dialog is opened from the menu: it has no trigger of its own.
// Defined once, an inline component would be a new type (so remounted) on each render
const NoTrigger = () => null;

// Same row actions as the forms list: edit inline, the rest in the ⋮ menu
export const WorkflowActions: FunctionComponent<Props> = ({
    workflow,
    onDelete,
}) => {
    // Bumped to open a fresh delete dialog from the menu
    const [deleteDialogKey, setDeleteDialogKey] = useState(0);
    // Duplicating creates a workflow: confirmed first, as it is easy to misclick in the menu
    const [isDuplicateOpen, setIsDuplicateOpen] = useState(false);
    const { formatMessage } = useSafeIntl();
    const redirectTo = useRedirectTo();
    const { mutate: duplicateWorkflow, isLoading: isDuplicating } =
        useApiValidationWorkflowsDuplicateCreate({
            mutation: {
                // Open the copy so it can be edited and linked to forms
                onSuccess: copy =>
                    redirectTo(
                        baseUrls.validationWorkflowsConfigurationDetail,
                        { slug: copy.slug },
                    ),
            },
        });

    const { slug, name } = workflow;
    const openDuplicateDialog = useCallback(() => setIsDuplicateOpen(true), []);
    const closeDuplicateDialog = useCallback(
        () => setIsDuplicateOpen(false),
        [],
    );
    const handleDuplicate = useCallback(
        () => duplicateWorkflow({ slug }),
        [duplicateWorkflow, slug],
    );
    const handleDelete = useCallback(() => onDelete(slug), [onDelete, slug]);
    const openDeleteDialog = useCallback(
        () => setDeleteDialogKey(key => key + 1),
        [],
    );

    const actions: TableAction[] = useMemo(
        () => [
            {
                key: 'edit',
                label: MESSAGES.edit,
                icon: <Edit />,
                href: `/${baseUrls.validationWorkflowsConfigurationDetail}/slug/${slug}`,
            },
            {
                key: 'duplicate',
                label: MESSAGES.duplicate,
                icon: <FileCopy />,
                menu: true,
                disabled: isDuplicating,
                onClick: openDuplicateDialog,
            },
            { type: 'divider' },
            {
                key: 'delete',
                label: MESSAGES.delete,
                icon: <Delete />,
                menu: true,
                color: 'error.main',
                onClick: openDeleteDialog,
            },
        ],
        [slug, isDuplicating, openDuplicateDialog, openDeleteDialog],
    );

    return (
        <>
            <ActionsCell actions={actions} maxInline={1} />
            <ConfirmCancelModal
                open={isDuplicateOpen}
                onClose={closeDuplicateDialog}
                closeDialog={closeDuplicateDialog}
                onCancel={closeDuplicateDialog}
                onConfirm={handleDuplicate}
                id={`duplicate-workflow-${slug}`}
                dataTestId="duplicate-workflow-modal"
                maxWidth="xs"
                titleMessage={formatMessage(MESSAGES.duplicateWorkflow)}
                confirmMessage={MESSAGES.duplicate}
                cancelMessage={MESSAGES.cancel}
            >
                <Typography
                    variant="body2"
                    color="text.secondary"
                    sx={{ overflowWrap: 'anywhere' }}
                >
                    {formatMessage(MESSAGES.duplicateWorkflowInfo, { name })}
                </Typography>
            </ConfirmCancelModal>
            {deleteDialogKey > 0 && (
                <DeleteDialog
                    key={deleteDialogKey}
                    defaultOpen
                    titleMessage={MESSAGES.deleteWorkflow}
                    onConfirm={handleDelete}
                    Trigger={NoTrigger}
                />
            )}
        </>
    );
};

import React, { FunctionComponent, useState } from 'react';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import TextField from '@mui/material/TextField/TextField';
import Typography from '@mui/material/Typography/Typography';
import { SimpleModal, useSafeIntl } from 'bluesquare-components';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../../messages';
import { useCompleteNode, useCompleteNodeByPass } from './useSaveNode';

type StepNode = { instanceId: number } & (
    | { nodeId: number; nodeSlug?: never }
    | { nodeSlug: string; nodeId?: never }
);

export type StepTarget = StepNode & {
    stepOrder: number;
};

type Props = StepNode & {
    closeDialog: () => void;
    approved: boolean;
    id: string;
    title: string;
    explanation?: string;
    commentLabel: string;
    commentRequired: boolean;
    visibility?: string;
    confirmLabel: string;
};

const styles: SxStyles = {
    explanation: { fontSize: 14, mb: 1 },
    footer: {
        display: 'flex',
        justifyContent: 'space-between',
        gap: 2,
        mt: 1,
        fontSize: 12,
        color: 'text.secondary',
    },
};

export const StepDecisionModal: FunctionComponent<Props> = ({
    instanceId,
    closeDialog,
    nodeId,
    nodeSlug,
    approved,
    id,
    title,
    explanation,
    commentLabel,
    commentRequired,
    visibility,
    confirmLabel,
}) => {
    const { formatMessage } = useSafeIntl();
    const [comment, setComment] = useState('');
    const completeNode = useCompleteNode(instanceId, nodeId ?? 0);
    const completeByPass = useCompleteNodeByPass(instanceId);
    const isSaving = completeNode.isLoading || completeByPass.isLoading;
    const canConfirm =
        (!commentRequired || comment.trim().length > 0) && !isSaving;
    const visibilityId = `${id}-visibility`;

    const confirm = async () => {
        const decision = { approved, comment: comment.trim() };
        try {
            if (nodeSlug) {
                await completeByPass.mutateAsync({
                    ...decision,
                    node: nodeSlug,
                });
            } else {
                await completeNode.mutateAsync(decision);
            }
            closeDialog();
        } catch {}
    };

    return (
        <SimpleModal
            open
            id={id}
            dataTestId={`${id}-modal`}
            maxWidth="sm"
            titleMessage={title}
            onClose={() => null}
            closeDialog={closeDialog}
            backdropClick={!isSaving}
            buttons={() => (
                <>
                    <Button
                        color="inherit"
                        onClick={closeDialog}
                        disabled={isSaving}
                        data-test="cancel-button"
                    >
                        {formatMessage(MESSAGES.cancel)}
                    </Button>
                    <Button
                        variant="contained"
                        color={approved ? 'primary' : 'error'}
                        onClick={confirm}
                        disabled={!canConfirm}
                        data-test="confirm-button"
                    >
                        {confirmLabel}
                    </Button>
                </>
            )}
        >
            {explanation && (
                <Typography sx={styles.explanation}>{explanation}</Typography>
            )}
            <TextField
                label={commentLabel}
                required={commentRequired}
                multiline
                minRows={4}
                fullWidth
                autoFocus
                value={comment}
                onChange={event => setComment(event.target.value)}
                InputLabelProps={{ shrink: true }}
                inputProps={
                    visibility
                        ? { 'aria-describedby': visibilityId }
                        : undefined
                }
                sx={{ mt: 2 }}
            />
            <Box sx={styles.footer}>
                <span id={visibilityId}>{visibility}</span>
                <span>
                    {formatMessage(
                        MESSAGES.characterCount,
                        numericValues({ count: comment.length }),
                    )}
                </span>
            </Box>
        </SimpleModal>
    );
};

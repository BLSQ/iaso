import React, { FunctionComponent, useState } from 'react';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import TextField from '@mui/material/TextField/TextField';
import Typography from '@mui/material/Typography/Typography';
import { SimpleModal, useSafeIntl } from 'bluesquare-components';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../../messages';
import { useRejectExplanation } from './useRejectExplanation';
import { useCompleteNode, useCompleteNodeByPass } from './useSaveNode';

/** The step being rejected: a pending node, or a later step taken now */
export type RejectTarget = {
    instanceId: number;
    /** Order of the step being rejected */
    stepOrder: number;
} & (
    | { nodeId: number; nodeSlug?: never }
    // a later step taken now, skipping the steps before it
    | { nodeSlug: string; nodeId?: never }
);

type Props = RejectTarget & {
    closeDialog: () => void;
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

/** Reject a validation step, with the reason required */
export const RejectSubmissionModal: FunctionComponent<Props> = ({
    instanceId,
    stepOrder,
    closeDialog,
    nodeId,
    nodeSlug,
}) => {
    const { formatMessage } = useSafeIntl();
    const [reason, setReason] = useState('');
    const { title, explanation } = useRejectExplanation(instanceId, stepOrder);
    const completeNode = useCompleteNode(instanceId, nodeId ?? 0);
    const completeByPass = useCompleteNodeByPass(instanceId);
    const isSaving = completeNode.isLoading || completeByPass.isLoading;
    const canReject = reason.trim().length > 0 && !isSaving;

    const reject = async () => {
        const comment = reason.trim();
        try {
            if (nodeSlug) {
                await completeByPass.mutateAsync({
                    approved: false,
                    node: nodeSlug,
                    comment,
                });
            } else {
                await completeNode.mutateAsync({ approved: false, comment });
            }
            closeDialog();
        } catch {
            // the snackbar reports the error: keep the dialog open to retry
        }
    };

    return (
        // SimpleModal rather than ConfirmCancelModal: the reject button is red
        <SimpleModal
            open
            id="reject-submission"
            dataTestId="reject-submission-modal"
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
                        color="error"
                        onClick={reject}
                        disabled={!canReject}
                        data-test="confirm-button"
                    >
                        {formatMessage(MESSAGES.rejectSubmission)}
                    </Button>
                </>
            )}
        >
            <Typography sx={styles.explanation}>{explanation}</Typography>
            {/* not InputComponent: its debounced textarea drops keystrokes, and
                the character count must follow every one */}
            <TextField
                label={formatMessage(MESSAGES.reasonForRejection)}
                required
                multiline
                minRows={4}
                fullWidth
                autoFocus
                value={reason}
                onChange={event => setReason(event.target.value)}
                InputLabelProps={{ shrink: true }}
                inputProps={{
                    'aria-describedby': 'reject-submission-visibility',
                }}
                sx={{ mt: 2 }}
            />
            <Box sx={styles.footer}>
                <span id="reject-submission-visibility">
                    {formatMessage(MESSAGES.rejectionVisibility)}
                </span>
                <span>
                    {formatMessage(
                        MESSAGES.characterCount,
                        numericValues({ count: reason.length }),
                    )}
                </span>
            </Box>
        </SimpleModal>
    );
};

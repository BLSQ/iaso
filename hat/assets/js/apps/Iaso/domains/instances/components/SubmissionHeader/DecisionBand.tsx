import React, { FunctionComponent, useState } from 'react';
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline';
import CheckIcon from '@mui/icons-material/Check';
import HourglassBottomIcon from '@mui/icons-material/HourglassBottom';
import ReplayIcon from '@mui/icons-material/Replay';
import Avatar from '@mui/material/Avatar/Avatar';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../../messages';
import { RejectStepButton } from '../ValidationWorkflow/RejectStepButton';
import { useCompleteNode } from '../ValidationWorkflow/useSaveNode';
import { ValidationApproveModal } from '../ValidationWorkflow/ValidationModal';
import { PendingDecision } from './pendingDecision';

type Props = {
    instanceId: number;
    decision: PendingDecision;
};

const styles: SxStyles = {
    root: {
        display: 'flex',
        alignItems: 'flex-start',
        gap: 2,
        flexWrap: 'wrap',
    },
    avatar: {
        width: 32,
        height: 32,
        bgcolor: 'grey.200',
        color: 'text.primary',
    },
    texts: { flex: 1, minWidth: 220 },
    title: { fontSize: 15, fontWeight: 500 },
    meta: { fontSize: 13, color: 'text.secondary' },
    resubmitted: {
        display: 'flex',
        alignItems: 'center',
        gap: 0.5,
        fontSize: 13,
        mt: 0.25,
    },
    actions: { display: 'flex', alignItems: 'center', gap: 1.5 },
};

/**
 * Band at the top of the submission page while a validation step is waiting on
 * the current user: the decision can be taken without scrolling to the
 * validation box.
 */
export const DecisionBand: FunctionComponent<Props> = ({
    instanceId,
    decision,
}) => {
    const { formatMessage } = useSafeIntl();
    const [isCommentOpen, setIsCommentOpen] = useState(false);
    const { mutate: complete, isLoading } = useCompleteNode(
        instanceId,
        decision.nodeId,
    );

    return (
        <Box sx={styles.root} data-testid="decision-band">
            <Avatar sx={styles.avatar}>
                <HourglassBottomIcon fontSize="small" />
            </Avatar>
            <Box sx={styles.texts}>
                <Typography sx={styles.title}>
                    {formatMessage(MESSAGES.waitingForYourDecision)}
                </Typography>
                <Typography sx={styles.meta}>
                    {formatMessage(MESSAGES.pendingStep, {
                        order: `${decision.order}`,
                        total: `${decision.totalSteps}`,
                        step: decision.stepName,
                        days: `${decision.pendingForDays}`,
                    })}
                </Typography>
                {decision.resubmittedAfterRejection && (
                    <Typography component="div" sx={styles.resubmitted}>
                        <ReplayIcon fontSize="inherit" color="warning" />
                        {formatMessage(
                            decision.rejectedByCurrentUser
                                ? MESSAGES.resubmittedAfterYourRejection
                                : MESSAGES.resubmittedAfterRejection,
                        )}
                    </Typography>
                )}
            </Box>
            <Box sx={styles.actions}>
                <RejectStepButton
                    disabled={isLoading}
                    instanceId={instanceId}
                    nodeId={decision.nodeId}
                    stepOrder={decision.order}
                />
                <Button
                    color="inherit"
                    startIcon={<ChatBubbleOutlineIcon />}
                    onClick={() => setIsCommentOpen(true)}
                    disabled={isLoading}
                >
                    {formatMessage(MESSAGES.comment)}
                </Button>
                <Button
                    variant="contained"
                    startIcon={<CheckIcon />}
                    onClick={() => complete({ approved: true })}
                    disabled={isLoading}
                >
                    {formatMessage(MESSAGES.approveStep, {
                        order: `${decision.order}`,
                    })}
                </Button>
            </Box>
            {/* the comment travels with the approval */}
            {isCommentOpen && (
                <ValidationApproveModal
                    isOpen
                    closeDialog={() => setIsCommentOpen(false)}
                    instanceId={instanceId}
                    nodeId={decision.nodeId}
                />
            )}
        </Box>
    );
};

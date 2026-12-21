import React, { FunctionComponent, useState } from 'react';
import CloseIcon from '@mui/icons-material/Close';
import { useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../messages';
import { RejectSubmissionModal, RejectTarget } from './RejectSubmissionModal';
import { ValidateButton } from './ValidateButton';

type Props = RejectTarget & {
    size?: 'small' | 'medium';
    disabled?: boolean;
};

/** "Reject" button opening the rejection dialog, where the reason is required */
export const RejectStepButton: FunctionComponent<Props> = ({
    size = 'medium',
    disabled = false,
    ...target
}) => {
    const { formatMessage } = useSafeIntl();
    const [isOpen, setIsOpen] = useState(false);
    return (
        <>
            <ValidateButton
                size={size}
                variant="outlined"
                color="error"
                startIcon={<CloseIcon />}
                onClick={() => setIsOpen(true)}
                disabled={disabled}
                buttonText={formatMessage(MESSAGES.reject)}
            />
            {isOpen && (
                <RejectSubmissionModal
                    {...target}
                    closeDialog={() => setIsOpen(false)}
                />
            )}
        </>
    );
};

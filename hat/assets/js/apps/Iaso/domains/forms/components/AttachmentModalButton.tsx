import React, { FunctionComponent } from 'react';
import FileUploadIcon from '@mui/icons-material/FileUpload';
import Button from '@mui/material/Button/Button';
import { useSafeIntl } from 'bluesquare-components';

import MESSAGES from '../messages';

type Props = {
    onClick: () => void;
    dataTestId?: string;
};

export const AttachmentModalButton: FunctionComponent<Props> = ({
    onClick,
    dataTestId,
}) => {
    const { formatMessage } = useSafeIntl();
    return (
        <Button
            color="primary"
            data-test={dataTestId}
            onClick={onClick}
            variant="contained"
            startIcon={<FileUploadIcon />}
        >
            {formatMessage(MESSAGES.attachmentModalTitle)}
        </Button>
    );
};

import React, { FunctionComponent } from 'react';
import Add from '@mui/icons-material/Add';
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
            size="small"
            startIcon={<Add />}
        >
            {formatMessage(MESSAGES.addUpdate)}
        </Button>
    );
};

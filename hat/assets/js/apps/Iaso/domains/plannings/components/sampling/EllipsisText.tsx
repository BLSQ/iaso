import React, { FC, useCallback, useState } from 'react';
import Box from '@mui/material/Box/Box';
import Tooltip from '@mui/material/Tooltip/Tooltip';
import { SxStyles } from 'Iaso/types/general';

const styles = {
    text: {
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
    },
} satisfies SxStyles;

type Props = {
    text: string;
};

export const EllipsisText: FC<Props> = ({ text }) => {
    const [isTruncated, setIsTruncated] = useState(false);
    const checkTruncated = useCallback(
        (event: React.MouseEvent<HTMLElement>) => {
            const { scrollWidth, clientWidth } = event.currentTarget;
            setIsTruncated(scrollWidth > clientWidth);
        },
        [],
    );
    return (
        <Tooltip title={isTruncated ? text : ''}>
            <Box sx={styles.text} onMouseEnter={checkTruncated}>
                {text}
            </Box>
        </Tooltip>
    );
};

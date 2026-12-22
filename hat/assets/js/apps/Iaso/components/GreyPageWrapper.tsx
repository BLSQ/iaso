import React, { FC, ReactNode, useMemo } from 'react';
import Box from '@mui/material/Box/Box';
import type { Theme } from '@mui/material/styles';
import Typography from '@mui/material/Typography/Typography';
import type { Breakpoint } from '@mui/system/createTheme/createBreakpoints';
import { SystemStyleObject } from '@mui/system/styleFunctionSx/styleFunctionSx';
import { MENU_HEIGHT_WITHOUT_TABS } from 'Iaso/constants/uiConstants';
import { SxStyles } from 'Iaso/types/general';
import { MainWrapper } from './MainWrapper';

const HEADER_HEIGHT = '80px';
export const GREY_PAGE_BODY_PADDING_Y = 4;

const styles = {
    root: {
        backgroundColor: theme => theme.palette.primary.background,
        padding: 0,
    },
    headerContainer: {
        borderBottom: theme => `1px solid ${theme.palette.divider}`,
        backgroundColor: 'white',
        height: HEADER_HEIGHT,
    },
    header: {
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        gap: 2,
        height: '100%',
    },
    title: {
        display: 'flex',
        alignItems: 'center',
        gap: 2,
        minWidth: 0,
    },
    bodyContainer: {
        display: 'flex',
        flexDirection: 'column',
        boxSizing: 'border-box',
        height: `calc(100vh - ${MENU_HEIGHT_WITHOUT_TABS}px - ${HEADER_HEIGHT})`,
        overflow: 'auto',
        py: GREY_PAGE_BODY_PADDING_Y,
    },
    body: {
        display: 'flex',
        flexDirection: 'column',
        flex: 1,
    },
    // Keeps the content within the screen height: it must scroll its own parts.
    fillHeightBody: {
        minHeight: 0,
    },
} satisfies SxStyles;

const getContentWidthStyle = (
    maxWidth?: Breakpoint,
): SystemStyleObject<Theme> =>
    maxWidth
        ? {
              width: '100%',
              boxSizing: 'border-box',
              maxWidth: (theme: Theme) => theme.breakpoints.values[maxWidth],
              mx: 'auto',
              px: { xs: 2, md: 0 },
          }
        : { width: '100%', boxSizing: 'border-box', px: 4 };

type Props = {
    title: ReactNode;
    actions?: ReactNode;
    maxWidth?: Breakpoint;
    fillHeight?: boolean;
    children: ReactNode;
};

export const GreyPageWrapper: FC<Props> = ({
    title,
    actions,
    maxWidth,
    fillHeight = false,
    children,
}) => {
    const { header, body } = useMemo(() => {
        const contentWidthStyle = getContentWidthStyle(maxWidth);
        return {
            header: { ...styles.header, ...contentWidthStyle },
            body: {
                ...styles.body,
                ...contentWidthStyle,
                ...(fillHeight ? styles.fillHeightBody : {}),
            },
        };
    }, [maxWidth, fillHeight]);
    return (
        <MainWrapper sx={styles.root}>
            <Box sx={styles.headerContainer}>
                <Box sx={header}>
                    <Typography variant="h6" component="div" sx={styles.title}>
                        {title}
                    </Typography>
                    <Box>{actions}</Box>
                </Box>
            </Box>
            <Box sx={styles.bodyContainer}>
                <Box sx={body}>{children}</Box>
            </Box>
        </MainWrapper>
    );
};

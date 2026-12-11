import React, { FunctionComponent, useMemo } from 'react';
import CalendarTodayOutlined from '@mui/icons-material/CalendarTodayOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import NorthEast from '@mui/icons-material/NorthEast';
import Box from '@mui/material/Box/Box';
import Link from '@mui/material/Link/Link';
import type { Theme } from '@mui/material/styles';
import useTheme from '@mui/material/styles/useTheme';
import { useSafeIntl } from 'bluesquare-components';
import InputComponent from '../../../components/forms/InputComponent';
import {
    NO_PERIOD,
    periodTypeOptionsWithNoPeriod,
} from '../../periods/constants';
import MESSAGES from '../messages';

// InputComponent has no adornments: the icons are placed over the input
const iconStyle = {
    position: 'absolute',
    top: '50%',
    transform: 'translateY(-50%)',
    pointerEvents: 'none',
} as const;

// The input styles need the theme colours: the label background is a gradient
const getInputStyle = (theme: Theme) =>
    ({
        '& .MuiOutlinedInput-root': {
            backgroundColor: theme.palette.grey[100],
        },
        // Room for the icons on both sides of the value
        '& .MuiOutlinedInput-input': {
            paddingLeft: 5.5,
            paddingRight: 5.5,
        },
        // Readable value: it is displayed here, edited elsewhere
        '& .MuiOutlinedInput-input.Mui-disabled': {
            color: 'text.primary',
            WebkitTextFillColor: 'currentColor',
        },
        // The border has no gap for the label: bluesquare hides it behind an opaque label.
        // The border line crosses the middle of the label, so its top half has the colour
        // of the card and its bottom half the colour of the input
        '& .MuiInputLabel-root': {
            background: `linear-gradient(to bottom, ${theme.palette.background.paper} 50%, ${theme.palette.grey[100]} 50%)`,
        },
        '& .MuiInputLabel-root.Mui-disabled': {
            color: 'text.secondary',
        },
        // Dashed border: the value can't be edited here
        '& .MuiOutlinedInput-root .MuiOutlinedInput-notchedOutline, & .MuiOutlinedInput-root.Mui-disabled .MuiOutlinedInput-notchedOutline':
            {
                borderStyle: 'dashed',
                borderColor: 'divider',
            },
    }) as const;

const styles = {
    calendarIcon: { ...iconStyle, left: 14, color: 'text.secondary' },
    lockIcon: { ...iconStyle, right: 14 },
    editLink: {
        mt: 0.5,
        display: 'inline-flex',
        alignItems: 'center',
        gap: 0.5,
    },
    editLinkIcon: { fontSize: 14 },
} as const;

type Props = {
    periodType?: string | null;
    // Opens the place where the period type is edited. Not wired yet: the Period & Deadline tab doesn't exist
    onEditPeriodType?: () => void;
};

// Read-only display of the period type in the details tab: it is edited elsewhere
export const FormPeriodTypeField: FunctionComponent<Props> = ({
    periodType,
    onEditPeriodType,
}) => {
    const { formatMessage } = useSafeIntl();
    const theme = useTheme();
    const inputStyle = useMemo(() => getInputStyle(theme), [theme]);
    const periodTypeLabel = useMemo(() => {
        const option = periodTypeOptionsWithNoPeriod.find(
            periodOption => periodOption.value === (periodType || NO_PERIOD),
        );
        return option ? formatMessage(option.label) : '';
    }, [periodType, formatMessage]);

    return (
        <Box mt={2}>
            <Box position="relative">
                <InputComponent
                    type="text"
                    keyValue="period_type_display"
                    value={periodTypeLabel}
                    label={MESSAGES.periodType}
                    disabled
                    withMarginTop={false}
                    wrapperSx={inputStyle}
                />
                <CalendarTodayOutlined
                    fontSize="small"
                    sx={styles.calendarIcon}
                />
            </Box>
            <Link
                component="button"
                type="button"
                variant="caption"
                underline="hover"
                onClick={onEditPeriodType}
                sx={styles.editLink}
            >
                {formatMessage(MESSAGES.editPeriodType)}
                <NorthEast sx={styles.editLinkIcon} />
            </Link>
        </Box>
    );
};

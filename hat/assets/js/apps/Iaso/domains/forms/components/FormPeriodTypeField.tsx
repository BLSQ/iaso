import React, { FunctionComponent, useMemo } from 'react';
import CalendarTodayOutlined from '@mui/icons-material/CalendarTodayOutlined';
import NorthEast from '@mui/icons-material/NorthEast';
import Box from '@mui/material/Box/Box';
import Link from '@mui/material/Link/Link';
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

const styles = {
    // Default disabled input, with room for the calendar icon before the value
    input: {
        '& .MuiOutlinedInput-input': {
            paddingLeft: 5.5,
        },
    },
    calendarIcon: { ...iconStyle, left: 14, color: 'text.secondary' },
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
                    wrapperSx={styles.input}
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

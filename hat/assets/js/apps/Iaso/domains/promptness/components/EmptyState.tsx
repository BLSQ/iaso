import React, { FunctionComponent } from 'react';
import FilterList from '@mui/icons-material/FilterList';
import ListAlt from '@mui/icons-material/ListAlt';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Divider from '@mui/material/Divider/Divider';
import Paper from '@mui/material/Paper/Paper';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { Link as RouterLink } from 'react-router-dom';
import { baseUrls } from 'Iaso/constants/urls';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../messages';
import {
    RequiredFilterStep,
    RequiredFilterStepRow,
} from './RequiredFilterStepRow';

type Props = {
    steps: RequiredFilterStep[];
    onAddFilters: () => void;
};

const styles: SxStyles = {
    root: {
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        textAlign: 'center',
        mt: 2,
        px: 2,
        py: 6,
    },
    content: {
        width: '100%',
        maxWidth: 560,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
    },
    icon: {
        fontSize: 40,
        color: 'primary.main',
    },
    description: {
        mt: 1,
        color: 'text.secondary',
    },
    steps: {
        width: '100%',
        display: 'flex',
        flexDirection: 'column',
        gap: 1,
        mt: 3,
    },
    actions: {
        mt: 3,
    },
    divider: {
        width: '100%',
        mt: 3,
        mb: 2,
    },
    footer: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexWrap: 'wrap',
        gap: 1,
        color: 'text.secondary',
    },
};

// Displayed instead of the results while the required filters are not set
export const EmptyState: FunctionComponent<Props> = ({
    steps,
    onAddFilters,
}) => {
    const { formatMessage } = useSafeIntl();
    const remaining = steps.filter(step => step.status !== 'done').length;
    return (
        <Paper sx={styles.root}>
            <Box sx={styles.content}>
                <FilterList sx={styles.icon} />
                <Typography variant="h6" mt={1}>
                    {formatMessage(MESSAGES.requiredFiltersTitle, {
                        count: `${remaining}`,
                    })}
                </Typography>
                <Typography variant="body2" sx={styles.description}>
                    {formatMessage(MESSAGES.requiredFiltersInfo)}
                </Typography>
                <Box sx={styles.steps}>
                    {steps.map((step, index) => (
                        <RequiredFilterStepRow
                            key={step.key}
                            step={step}
                            number={index + 1}
                        />
                    ))}
                </Box>
                <Box sx={styles.actions}>
                    <Button
                        variant="contained"
                        color="primary"
                        startIcon={<FilterList />}
                        onClick={onAddFilters}
                    >
                        {formatMessage(MESSAGES.addFilters)}
                    </Button>
                </Box>
                <Divider sx={styles.divider} />
                <Box sx={styles.footer}>
                    <Typography variant="body2">
                        {formatMessage(MESSAGES.startFromForm)}
                    </Typography>
                    <Button
                        color="primary"
                        startIcon={<ListAlt />}
                        component={RouterLink}
                        to={`/${baseUrls.forms}`}
                    >
                        {formatMessage(MESSAGES.browseForms)}
                    </Button>
                </Box>
            </Box>
        </Paper>
    );
};

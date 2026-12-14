import React, { FunctionComponent } from 'react';
import Avatar from '@mui/material/Avatar/Avatar';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import moment from 'moment';
import { Timeline } from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';
import { SxStyles } from 'Iaso/types/general';
import { getLocaleDateFormat } from 'Iaso/utils/dates';

const styles: SxStyles = {
    root: { display: 'flex', alignItems: 'center', gap: 1.25, mt: 1 },
    avatar: {
        width: 28,
        height: 28,
        fontSize: 11,
        bgcolor: 'grey.200',
        color: 'text.primary',
    },
    name: { fontSize: 13 },
    details: { fontSize: 12, color: 'text.secondary' },
};

/** "Jean Mbala" -> "JM" */
const getInitials = (name: string): string =>
    name
        .split(/\s+/)
        .filter(Boolean)
        .slice(0, 2)
        .map(part => part[0].toUpperCase())
        .join('');

/** Who completed a step: name, roles and date, e.g. "Validateur DRSP · 12/11/2026 10:30" */
export const StepActor: FunctionComponent<{ item: Timeline }> = ({ item }) => {
    if (!item.updated_by) {
        return null;
    }
    const details = [
        ...(item.updated_by_roles ?? []).map(role => role.name),
        moment(item.updated_at).format(getLocaleDateFormat('LTS')),
    ].join(' · ');
    return (
        <Box sx={styles.root}>
            <Avatar sx={styles.avatar}>{getInitials(item.updated_by)}</Avatar>
            <Box>
                <Typography sx={styles.name}>{item.updated_by}</Typography>
                <Typography sx={styles.details}>{details}</Typography>
            </Box>
        </Box>
    );
};

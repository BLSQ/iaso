import React, { FunctionComponent, ReactNode } from 'react';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import AccordionDetails from '@mui/material/AccordionDetails/AccordionDetails';
import AccordionSummary from '@mui/material/AccordionSummary/AccordionSummary';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { Accordion } from 'Iaso/components/Accordion/Accordion';
import { SxStyles } from 'Iaso/types/general';

export type RailRowTone = 'muted' | 'info' | 'success' | 'warning' | 'error';

const toneStyles: Record<RailRowTone, { color: string }> = {
    muted: { color: 'text.disabled' },
    info: { color: 'primary.main' },
    success: { color: 'success.dark' },
    warning: { color: 'warning.dark' },
    error: { color: 'error.dark' },
};

const styles: SxStyles = {
    // each row is its own card, the rail spaces them out
    root: {
        borderRadius: 1,
        overflow: 'hidden',
        // the shared Accordion drops the bottom border of stacked rows
        '&:not(:last-child)': {
            borderBottom: 1,
            borderColor: 'divider',
        },
    },
    accordionSummary: {
        px: 2,
        minWidth: 0,
        // flex items default to min-width: auto and won't shrink below
        // their text, which blocks text-overflow: ellipsis on the state
        '& .MuiAccordionSummary-content': {
            my: 1.25,
            minWidth: 0,
            overflow: 'hidden',
        },
    },
    accordionSummaryContainer: {
        display: 'flex',
        alignItems: 'center',
        gap: 1.4,
        width: '100%',
        minWidth: 0,
        overflow: 'hidden',
    },
    label: {
        flex: '0 0 auto',
        fontSize: 14,
        fontWeight: 500,
    },
    state: {
        fontSize: 13,
        fontWeight: 500,
        // leftover space, not content width — otherwise the row grows instead of truncating
        flex: '1 1 0%',
        minWidth: 0,
        // pushed against the expand chevron, at the right end of the row
        textAlign: 'right',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
    },
    accordionDetails: {
        px: 2,
        pt: 0,
        pb: 2,
    },
};

type Props = {
    icon: ReactNode;
    label: string;
    /** Short summary shown on the collapsed row, e.g. "Unlocked" or "3 files" */
    state?: string;
    tone?: RailRowTone;
    defaultExpanded?: boolean;
    children: ReactNode;
};

/**
 * One collapsible row of the submission detail rail: an icon, a label, and a
 * short state summary that lets the user skip the row without opening it.
 */
export const RailRow: FunctionComponent<Props> = ({
    icon,
    label,
    state,
    tone = 'muted',
    defaultExpanded = false,
    children,
}) => {
    const tones = toneStyles[tone];
    return (
        <Accordion defaultExpanded={defaultExpanded} sx={styles.root}>
            <AccordionSummary
                expandIcon={<ExpandMoreIcon fontSize="small" />}
                sx={styles.accordionSummary}
            >
                <Box sx={styles.accordionSummaryContainer}>
                    <Box sx={tones}>{icon}</Box>
                    <Typography sx={styles.label}>{label}</Typography>
                    {state && (
                        <Typography
                            title={state}
                            sx={{ ...styles.state, color: tones.color }}
                        >
                            {state}
                        </Typography>
                    )}
                </Box>
            </AccordionSummary>
            <AccordionDetails sx={styles.accordionDetails}>
                {children}
            </AccordionDetails>
        </Accordion>
    );
};

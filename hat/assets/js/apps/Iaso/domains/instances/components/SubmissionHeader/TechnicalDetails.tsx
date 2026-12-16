import React, { FunctionComponent, ReactNode, useState } from 'react';
import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Chip from '@mui/material/Chip/Chip';
import Collapse from '@mui/material/Collapse/Collapse';
import Link from '@mui/material/Link/Link';
import Typography from '@mui/material/Typography/Typography';
import { textPlaceholder, useSafeIntl } from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../../messages';
import { TechnicalRow } from './useTechnicalRows';

const styles: SxStyles = {
    toggle: {
        color: 'text.secondary',
        fontSize: 12,
        textTransform: 'none',
        mt: 1,
    },
    countBadge: { height: 20, fontSize: 12, ml: 0.75 },
    // labels and values both aligned to the start (left)
    row: {
        display: 'grid',
        gridTemplateColumns: '190px minmax(0, 1fr)',
        gap: 2,
        py: 0.9,
        borderBottom: 1,
        borderColor: 'divider',
    },
    label: { fontSize: 13, color: 'text.secondary' },
    value: { fontSize: 13, wordBreak: 'break-word' },
    empty: { fontSize: 13, color: 'text.disabled' },
    downloadXml: {
        display: 'inline-flex',
        alignItems: 'center',
        gap: 0.5,
        mt: 1.25,
        fontSize: 13,
    },
};

const isEmpty = (value: ReactNode): boolean =>
    value === undefined || value === null || value === '';

const Row: FunctionComponent<{ label: string; value: ReactNode }> = ({
    label,
    value,
}) => (
    <Box sx={styles.row}>
        <Typography component="span" sx={styles.label}>
            {label}
        </Typography>
        <Typography
            component="span"
            sx={isEmpty(value) ? styles.empty : styles.value}
        >
            {isEmpty(value) ? textPlaceholder : value}
        </Typography>
    </Box>
);

/** The technical details of the submission, folded away by default */
export const TechnicalDetails: FunctionComponent<{
    rows: TechnicalRow[];
    xmlFileUrl?: string;
}> = ({ rows, xmlFileUrl }) => {
    const { formatMessage } = useSafeIntl();
    const [isOpen, setIsOpen] = useState(false);
    return (
        <>
            <Button
                size="small"
                color="inherit"
                onClick={() => setIsOpen(current => !current)}
                aria-expanded={isOpen}
                startIcon={
                    <ExpandMoreIcon
                        sx={{
                            transition: 'transform .2s',
                            transform: isOpen ? 'rotate(180deg)' : 'none',
                        }}
                    />
                }
                sx={styles.toggle}
            >
                {formatMessage(MESSAGES.technicalDetails)}
                <Chip
                    size="small"
                    label={`${rows.length}`}
                    sx={styles.countBadge}
                />
            </Button>
            <Collapse in={isOpen} unmountOnExit>
                <Box>
                    {rows.map(([label, value]) => (
                        <Row key={label} label={label} value={value} />
                    ))}
                    {xmlFileUrl && (
                        <Link
                            href={xmlFileUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            underline="hover"
                            sx={styles.downloadXml}
                        >
                            <DescriptionOutlinedIcon fontSize="small" />
                            {formatMessage(MESSAGES.downloadXml)}
                        </Link>
                    )}
                </Box>
            </Collapse>
        </>
    );
};

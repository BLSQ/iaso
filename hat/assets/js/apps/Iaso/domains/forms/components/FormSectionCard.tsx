import React, { FunctionComponent, ReactNode, useState } from 'react';
import ExpandLess from '@mui/icons-material/ExpandLess';
import ExpandMore from '@mui/icons-material/ExpandMore';
import Box from '@mui/material/Box/Box';
import ButtonBase from '@mui/material/ButtonBase/ButtonBase';
import Collapse from '@mui/material/Collapse/Collapse';
import Paper from '@mui/material/Paper/Paper';
import Typography from '@mui/material/Typography/Typography';

type Props = {
    title: string;
    subtitle?: string;
    collapsible?: boolean;
    defaultExpanded?: boolean;
    action?: ReactNode;
    disableContentPadding?: boolean;
    children: ReactNode;
};

const SectionTitle: FunctionComponent<{ title: string; subtitle?: string }> = ({
    title,
    subtitle,
}) => (
    <Box textAlign="left">
        <Typography variant="subtitle1" component="h2">
            {title}
        </Typography>
        {subtitle && (
            <Typography variant="caption" color="text.secondary">
                {subtitle}
            </Typography>
        )}
    </Box>
);

type SubsectionProps = {
    title: string;
    subtitle?: string;
    children: ReactNode;
};

// A titled part of a card, e.g. "Fields" in the advanced settings
export const FormSubsection: FunctionComponent<SubsectionProps> = ({
    title,
    subtitle,
    children,
}) => (
    <Box component="section" mt={3} sx={{ '&:first-of-type': { mt: 1 } }}>
        <Typography variant="subtitle1" component="h3">
            {title}
        </Typography>
        {subtitle && (
            <Typography variant="caption" color="text.secondary" component="p">
                {subtitle}
            </Typography>
        )}
        {children}
    </Box>
);

export const FormSectionCard: FunctionComponent<Props> = ({
    title,
    subtitle,
    collapsible = false,
    defaultExpanded = false,
    action,
    disableContentPadding = false,
    children,
}) => {
    const [expanded, setExpanded] = useState(
        collapsible ? defaultExpanded : true,
    );
    const headerSx = {
        px: 2.5,
        py: 2,
        width: '100%',
        borderBottom: expanded ? 1 : 0,
        borderColor: 'divider',
    };
    return (
        <Paper elevation={1} sx={{ mb: 2 }}>
            {collapsible ? (
                <ButtonBase
                    onClick={() => setExpanded(!expanded)}
                    aria-expanded={expanded}
                    sx={{ ...headerSx, justifyContent: 'space-between' }}
                >
                    <SectionTitle title={title} subtitle={subtitle} />
                    {expanded ? <ExpandLess /> : <ExpandMore />}
                </ButtonBase>
            ) : (
                <Box
                    sx={{
                        ...headerSx,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 1,
                    }}
                >
                    <SectionTitle title={title} subtitle={subtitle} />
                    {action}
                </Box>
            )}
            <Collapse in={expanded} unmountOnExit>
                {disableContentPadding ? (
                    children
                ) : (
                    <Box px={2.5} pb={2.5} pt={1}>
                        {children}
                    </Box>
                )}
            </Collapse>
        </Paper>
    );
};

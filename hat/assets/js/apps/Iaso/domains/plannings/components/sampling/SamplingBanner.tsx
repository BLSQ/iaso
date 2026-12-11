import React, { FC } from 'react';
import CloseIcon from '@mui/icons-material/Close';
import ScienceOutlinedIcon from '@mui/icons-material/ScienceOutlined';
import IconButton from '@mui/material/IconButton/IconButton';
import Stack from '@mui/material/Stack/Stack';
import { alpha } from '@mui/material/styles';
import Tooltip from '@mui/material/Tooltip/Tooltip';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import { usePlanningContext } from '../../contexts/PlanningContext';
import MESSAGES from '../../messages';
import { LevelOrgUnitType } from '../orgUnitLevels/types';
import { useUsedSampling } from './useUsedSampling';
import { formatMismatch, getSamplingMismatch } from './utils';

const styles = {
    banner: {
        mx: 2,
        mt: 2,
        py: 1,
        pl: 2,
        pr: 1,
        borderRadius: 1,
        backgroundColor: theme => alpha(theme.palette.primary.main, 0.08),
    },
    icon: {
        color: 'primary.main',
    },
    text: {
        flex: 1,
    },
} satisfies SxStyles;

type Props = {
    levelsCount: number;
    types: LevelOrgUnitType[];
};

export const SamplingBanner: FC<Props> = ({ levelsCount, types }) => {
    const { formatMessage } = useSafeIntl();
    const { isReadOnly } = usePlanningContext();
    const { usedSampling, stopUsingSampling } = useUsedSampling(levelsCount);
    if (!usedSampling) return null;

    const mismatch = getSamplingMismatch(usedSampling, levelsCount, types);
    return (
        <Stack direction="row" alignItems="center" gap={1} sx={styles.banner}>
            <ScienceOutlinedIcon sx={styles.icon} />
            <Stack sx={styles.text}>
                <Typography variant="body2">
                    {formatMessage(MESSAGES.samplingInUse, {
                        id: `${usedSampling.id}`,
                        pipeline: usedSampling.pipeline_name,
                    })}
                </Typography>
                {mismatch && (
                    <Typography variant="body2" color="warning.dark">
                        {formatMismatch(
                            formatMessage,
                            usedSampling.id,
                            mismatch,
                        )}
                    </Typography>
                )}
            </Stack>
            {!isReadOnly && (
                <Tooltip title={formatMessage(MESSAGES.stopUsingSampling)}>
                    <IconButton size="small" onClick={stopUsingSampling}>
                        <CloseIcon fontSize="small" />
                    </IconButton>
                </Tooltip>
            )}
        </Stack>
    );
};

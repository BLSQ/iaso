import React, { FC, useCallback, useMemo, useState } from 'react';
import ScienceOutlinedIcon from '@mui/icons-material/ScienceOutlined';
import Button from '@mui/material/Button/Button';
import { useSafeIntl } from 'bluesquare-components';
import { SxStyles } from 'Iaso/types/general';
import { usePlanningContext } from '../../contexts/PlanningContext';
import MESSAGES from '../../messages';
import { SamplingResult } from '../../types';
import { LevelOrgUnitType } from '../orgUnitLevels/types';
import { OpenhexaIntegrationDrawer } from './OpenhexaIntegrationDrawer';
import { SamplingsDialog } from './SamplingsDialog';
import { useUsedSampling } from './useUsedSampling';
import { getLaunchSamplingBlocker, getPlanningLevelTypes } from './utils';

const styles = {
    button: { alignSelf: 'flex-start' },
} satisfies SxStyles;

type View = 'closed' | 'samplings' | 'newSampling';

type Props = {
    levelsCount: number;
    types: LevelOrgUnitType[];
};

export const SamplingsButton: FC<Props> = ({ levelsCount, types }) => {
    const { formatMessage } = useSafeIntl();
    const { planning, formik, isReadOnly } = usePlanningContext();
    const {
        levels = [],
        pipelineUuids = [],
        selected_sampling_result_id: usedSamplingId,
    } = formik.values;
    const [view, setView] = useState<View>('closed');

    const openSamplings = useCallback(() => setView('samplings'), []);
    const openNewSampling = useCallback(() => setView('newSampling'), []);
    const close = useCallback(() => setView('closed'), []);

    const levelTypes = useMemo(
        () => getPlanningLevelTypes(levels, levelsCount, types),
        [levels, levelsCount, types],
    );
    // Pipelines picked on the Info tab can be launched before the planning is saved.
    const planningWithFormPipelines = useMemo(
        () => planning && { ...planning, pipeline_uuids: pipelineUuids },
        [planning, pipelineUuids],
    );

    const { applySampling } = useUsedSampling(levelsCount);
    const handleUseSampling = useCallback(
        (sampling: SamplingResult) => {
            applySampling(sampling);
            setView('closed');
        },
        [applySampling],
    );

    if (!planningWithFormPipelines || !pipelineUuids.length) return null;
    return (
        <>
            <Button
                variant="outlined"
                size="small"
                sx={styles.button}
                startIcon={<ScienceOutlinedIcon />}
                onClick={openSamplings}
            >
                {formatMessage(MESSAGES.samplings)}
            </Button>
            <SamplingsDialog
                isOpen={view === 'samplings'}
                onClose={close}
                onUse={handleUseSampling}
                onNewSampling={openNewSampling}
                launchBlocker={getLaunchSamplingBlocker(formik.values)}
                planning={planningWithFormPipelines}
                usedSamplingId={usedSamplingId}
                levelsCount={levelsCount}
                types={types}
                disabled={isReadOnly}
            />
            <OpenhexaIntegrationDrawer
                planning={planningWithFormPipelines}
                isOpen={view === 'newSampling'}
                onClose={openSamplings}
                levelTypes={levelTypes}
                types={types}
                onUse={handleUseSampling}
                canUse={!isReadOnly}
            />
        </>
    );
};

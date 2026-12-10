import React, { FC, useCallback, useMemo, useState } from 'react';
import ScienceOutlinedIcon from '@mui/icons-material/ScienceOutlined';
import Button from '@mui/material/Button/Button';
import { useSafeIntl } from 'bluesquare-components';
import { useQueryClient } from 'react-query';
import { SxStyles } from 'Iaso/types/general';
import { usePlanningContext } from '../../contexts/PlanningContext';
import MESSAGES from '../../messages';
import { SamplingResult } from '../../types';
import { LevelOrgUnitType } from '../orgUnitLevels/types';
import { OpenhexaIntegrationDrawer } from './OpenhexaIntegrationDrawer';
import { SamplingsDialog } from './SamplingsDialog';
import {
    applySamplingGroupToLevels,
    canLaunchSampling,
    getPlanningLevelTypes,
} from './utils';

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
    const { setFieldValue } = formik;
    const [view, setView] = useState<View>('closed');
    const queryClient = useQueryClient();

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

    const [usedSamplingGroupId, setUsedSamplingGroupId] = useState(
        planning?.selected_sampling_result?.group_id,
    );
    const applySampling = useCallback(
        (sampling: SamplingResult) => {
            if (!sampling.group_id) return;
            // The sampling group is new: refresh the level group options so they include it.
            queryClient.invalidateQueries('groups');
            const samplingGroup = {
                id: sampling.group_id,
                name: sampling.group_details?.name ?? `${sampling.group_id}`,
            };
            setFieldValue(
                'levels',
                applySamplingGroupToLevels(
                    levels,
                    levelsCount,
                    samplingGroup,
                    usedSamplingGroupId,
                ),
            );
            setFieldValue('selected_sampling_result_id', sampling.id);
            setUsedSamplingGroupId(sampling.group_id);
            setView('closed');
        },
        [levels, levelsCount, queryClient, setFieldValue, usedSamplingGroupId],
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
                onUse={applySampling}
                onNewSampling={openNewSampling}
                canLaunch={canLaunchSampling(planningWithFormPipelines)}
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
                onUse={applySampling}
                canUse={!isReadOnly}
            />
        </>
    );
};

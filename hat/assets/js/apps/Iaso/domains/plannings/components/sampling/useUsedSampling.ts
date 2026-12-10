import { useCallback } from 'react';
import { useQueryClient } from 'react-query';
import { usePlanningContext } from '../../contexts/PlanningContext';
import {
    getPlanningSamplingQueryKey,
    useGetPlanningSampling,
} from '../../hooks/requests/useGetPlanningSamplingResults';
import { SamplingResult } from '../../types';
import {
    applySamplingGroupToLevels,
    removeSamplingGroupFromLevels,
} from './utils';

type UsedSampling = {
    usedSampling?: SamplingResult;
    applySampling: (sampling: SamplingResult) => void;
    stopUsingSampling: () => void;
};

export const useUsedSampling = (levelsCount: number): UsedSampling => {
    const { formik } = usePlanningContext();
    const { levels = [], selected_sampling_result_id: usedSamplingId } =
        formik.values;
    const { setFieldValue } = formik;
    const queryClient = useQueryClient();
    const { data } = useGetPlanningSampling(usedSamplingId);
    const usedSampling = data?.id === usedSamplingId ? data : undefined;
    const usedSamplingGroupId = usedSampling?.group_id;

    const applySampling = useCallback(
        (sampling: SamplingResult) => {
            if (!sampling.group_id) return;
            queryClient.setQueryData(
                getPlanningSamplingQueryKey(sampling.id),
                sampling,
            );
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
        },
        [levels, levelsCount, queryClient, setFieldValue, usedSamplingGroupId],
    );

    const stopUsingSampling = useCallback(() => {
        if (usedSamplingGroupId) {
            setFieldValue(
                'levels',
                removeSamplingGroupFromLevels(levels, usedSamplingGroupId),
            );
        }
        setFieldValue('selected_sampling_result_id', null);
    }, [levels, setFieldValue, usedSamplingGroupId]);

    return { usedSampling, applySampling, stopUsingSampling };
};

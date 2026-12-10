import React, {
    Dispatch,
    FunctionComponent,
    SetStateAction,
    useCallback,
    useMemo,
} from 'react';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { useQueryClient } from 'react-query';
import InputComponent from 'Iaso/components/forms/InputComponent';
import { Parameters } from 'Iaso/domains/openHexa/components/Parameters';
import { useGetPipelineConfig } from 'Iaso/domains/openHexa/hooks/useGetPipelineConfig';
import { useGetPipelinesDropdown } from 'Iaso/domains/openHexa/hooks/useGetPipelines';
import {
    ParameterValues,
    Pipeline,
} from 'Iaso/domains/openHexa/types/pipeline';

import {
    LQASForm,
    ParameterValues as LQASParameterValues,
} from 'Iaso/domains/plannings/components/sampling/customForms/LQASForm';

import { Planning } from 'Iaso/domains/plannings/types';
import { useGetTaskDetails } from 'Iaso/domains/tasks/hooks/useGetTasks';
import { TaskStatus } from 'Iaso/domains/tasks/types';
import MESSAGES from '../../messages';
import { LevelOrgUnitType } from '../orgUnitLevels/types';

type Props = {
    planning: Planning;
    selectedPipelineId?: string;
    handleChangePipeline: (key: string, value: any) => void;
    pipeline?: Pipeline;
    parameterValues?: ParameterValues;
    setParameterValues: Dispatch<SetStateAction<ParameterValues | undefined>>;
    levelTypes: LevelOrgUnitType[][];
    setAllowConfirm: React.Dispatch<React.SetStateAction<boolean>>;
    taskStatus?: TaskStatus;
    taskId?: number;
};

export const PipelineSelect: FunctionComponent<Props> = ({
    planning,
    selectedPipelineId,
    handleChangePipeline,
    pipeline,
    parameterValues,
    setParameterValues,
    setAllowConfirm,
    levelTypes,
    taskStatus,
    taskId,
}) => {
    const { data: configData } = useGetPipelineConfig();
    const config = configData?.config || {};
    const { formatMessage } = useSafeIntl();
    const { data, isFetching: isFetchingPipelineUuids } =
        useGetPipelinesDropdown();
    const lQAS_code = config?.lqas_pipeline_code;
    const pipelineUuidsOptions = useMemo(
        () =>
            data?.filter(pipeline =>
                planning.pipeline_uuids?.includes(pipeline.value),
            ),
        [data, planning.pipeline_uuids],
    );

    const handleParameterChange = useCallback(
        (parameterName: string, value: any) => {
            setParameterValues(prev => ({
                ...prev,
                [parameterName]: value,
            }));
        },
        [setParameterValues],
    );

    const queryClient = useQueryClient();
    useGetTaskDetails(
        taskStatus === 'SUCCESS' ? taskId : undefined,
        false,
        data => {
            if (data.result?.group_id) {
                queryClient.invalidateQueries('planningSamplingResults');
            }
        },
    );

    return (
        <Box>
            <InputComponent
                type="select"
                keyValue="pipeline"
                loading={isFetchingPipelineUuids}
                options={pipelineUuidsOptions}
                value={isFetchingPipelineUuids ? undefined : selectedPipelineId}
                onChange={handleChangePipeline}
                label={MESSAGES.pipeline}
                required
                disabled={
                    isFetchingPipelineUuids ||
                    planning.pipeline_uuids?.length === 1
                }
            />
            <InputComponent
                type="text"
                onChange={handleParameterChange}
                keyValue="sampling_name"
                value={parameterValues?.sampling_name ?? ''}
                labelString={formatMessage(MESSAGES.samplingName)}
            />
            {pipeline && (
                <>
                    {!pipeline.currentVersion?.parameters && (
                        <Typography variant="body2">
                            {formatMessage(MESSAGES.noParameters)}
                        </Typography>
                    )}
                    {pipeline.code === lQAS_code && (
                        <LQASForm
                            levelTypes={levelTypes}
                            setAllowConfirm={setAllowConfirm}
                            parameterValues={
                                parameterValues as
                                    | LQASParameterValues
                                    | undefined
                            }
                            handleParameterChange={handleParameterChange}
                        />
                    )}
                    {pipeline.code !== lQAS_code && (
                        <Parameters
                            parameters={pipeline.currentVersion?.parameters}
                            parameterValues={parameterValues}
                            setParameterValues={setParameterValues}
                            setAllowConfirm={setAllowConfirm}
                        />
                    )}
                </>
            )}
        </Box>
    );
};

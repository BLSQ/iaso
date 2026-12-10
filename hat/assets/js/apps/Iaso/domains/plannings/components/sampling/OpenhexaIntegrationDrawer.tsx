import React, {
    FunctionComponent,
    useCallback,
    useEffect,
    useState,
} from 'react';
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import CheckIcon from '@mui/icons-material/Check';
import CloseIcon from '@mui/icons-material/Close';
import Alert from '@mui/material/Alert/Alert';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Drawer from '@mui/material/Drawer/Drawer';
import IconButton from '@mui/material/IconButton/IconButton';
import Paper from '@mui/material/Paper/Paper';
import Stack from '@mui/material/Stack/Stack';
import Typography from '@mui/material/Typography/Typography';
import { LoadingSpinner, useSafeIntl } from 'bluesquare-components';
import { useGetPipelineDetails } from 'Iaso/domains/openHexa/hooks/useGetPipelineDetails';
import { useLaunchTask } from 'Iaso/domains/openHexa/hooks/useLaunchTask';
import { ParameterValues } from 'Iaso/domains/openHexa/types/pipeline';

import { useGetLogs } from 'Iaso/domains/tasks/hooks/api';

import { TaskStatus } from 'Iaso/domains/tasks/types';
import { SxStyles } from 'Iaso/types/general';
import { useGetPlanningSamplings } from '../../hooks/requests/useGetPlanningSamplingResults';
import { useGetPipelineAccountConfig } from '../../hooks/useGetPipelineAccountConfig';
import MESSAGES from '../../messages';
import { Planning, SamplingResult } from '../../types';
import { LevelOrgUnitType } from '../orgUnitLevels/types';
import { PipelineInfos } from './PipelineInfos';
import { PipelineSelect } from './PipelineSelect';
import {
    formatMismatch,
    getSamplingMismatch,
    getSamplingStatus,
} from './utils';

type Props = {
    planning: Planning;
    isOpen: boolean;
    onClose: () => void;
    levelTypes: LevelOrgUnitType[][];
    types: LevelOrgUnitType[];
    onUse: (sampling: SamplingResult) => void;
    canUse: boolean;
};

const styles: SxStyles = {
    icon: {
        mr: 1,
    },
    box: {
        width: '600px',
    },
    container: {
        overflow: 'auto',
        p: 2,
        height: 'calc(100vh - 66px)',
    },
    containerHidden: {
        height: '0',
        overflow: 'hidden',
    },
    paper: {
        p: 2,
    },
    title: {
        flex: 1,
    },
    alert: {
        mb: 2,
    },
};

const parametersToRemove = [
    'task_id',
    'pipeline_id',
    'connection_host',
    'connection_token',
    'sampling_name',
    'planning_id',
];

export const OpenhexaIntegrationDrawer: FunctionComponent<Props> = ({
    planning,
    isOpen,
    onClose,
    levelTypes,
    types,
    onUse,
    canUse,
}) => {
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [parameterValues, setParameterValues] = useState<
        ParameterValues | undefined
    >(undefined);
    const [currentStep, setCurrentStep] = useState(1);
    const [allowConfirm, setAllowConfirm] = useState(false);
    const [selectedPipelineId, setSelectedPipelineId] = useState<
        string | undefined
    >(
        planning.pipeline_uuids?.length === 1
            ? planning.pipeline_uuids?.[0]
            : undefined,
    );

    const { formatMessage } = useSafeIntl();

    const [singlePipelineId] =
        planning.pipeline_uuids?.length === 1 ? planning.pipeline_uuids : [];
    useEffect(() => {
        if (singlePipelineId) setSelectedPipelineId(singlePipelineId);
    }, [singlePipelineId]);

    const accountConfig = useGetPipelineAccountConfig(selectedPipelineId);
    const pipelineParameters = accountConfig?.parameters;
    const pipelineParametersKeys = pipelineParameters
        ? Object.keys(pipelineParameters)
        : [];
    const { data: pipeline, isFetching: isFetchingPipeline } =
        useGetPipelineDetails(selectedPipelineId, [
            ...pipelineParametersKeys,
            ...parametersToRemove,
        ]);
    const {
        mutate: launchTask,
        data: launchResult,
        error,
        isLoading: isLaunchingTask,
    } = useLaunchTask(selectedPipelineId, pipeline?.currentVersion?.id, false);
    const taskId = launchResult?.task?.id;
    const [taskStatus, setTaskStatus] = useState<TaskStatus | undefined>(
        undefined,
    );

    const isPipelineActive =
        (!taskStatus || taskStatus === 'RUNNING' || taskStatus === 'QUEUED') &&
        currentStep === 2;

    const { data: taskLogs, isFetching: isFetchingTaskLogs } = useGetLogs(
        taskId,
        isPipelineActive,
    );
    useEffect(() => {
        if (taskLogs && taskLogs.status !== taskStatus) {
            setTaskStatus(taskLogs.status);
        }
    }, [taskLogs, taskStatus]);
    // The launched run is on the first page: samplings are listed newest first.
    const { data: samplings } = useGetPlanningSamplings(
        planning.id,
        1,
        taskStatus === 'SUCCESS',
    );
    const launchedSampling = samplings?.results?.find(
        sampling => taskId !== undefined && sampling.task_id === taskId,
    );
    const launchedSamplingSucceeded =
        launchedSampling && getSamplingStatus(launchedSampling) === 'succeeded';
    const mismatch =
        launchedSampling && launchedSamplingSucceeded
            ? getSamplingMismatch(launchedSampling, levelTypes.length, types)
            : undefined;
    const canUseLaunchedSampling =
        canUse && launchedSamplingSucceeded && !mismatch;

    const handleSubmit = useCallback(() => {
        setIsSubmitting(true);
        setCurrentStep(2);
        const parameters: Record<string, any> = {
            ...parameterValues,
            planning_id: planning.id,
            pipeline_id: selectedPipelineId,
            ...pipelineParameters,
        };
        launchTask(parameters);
    }, [
        launchTask,
        parameterValues,
        planning.id,
        selectedPipelineId,
        pipelineParameters,
    ]);
    const handleChangePipeline = (_: string, value?: string) => {
        setSelectedPipelineId(value);
        setParameterValues(undefined);
        setAllowConfirm(false);
    };

    const handleReset = useCallback(() => {
        setCurrentStep(1);
        setTaskStatus(undefined);
    }, []);
    const handleUseLaunchedSampling = useCallback(() => {
        if (!launchedSampling) return;
        onUse(launchedSampling);
        handleReset();
    }, [launchedSampling, onUse, handleReset]);
    useEffect(() => {
        if (isSubmitting && !isLaunchingTask) {
            setIsSubmitting(false);
        }
    }, [isSubmitting, isLaunchingTask]);
    return (
        <Drawer
            open={isOpen}
            onClose={onClose}
            anchor="right"
            keepMounted
            ModalProps={{
                keepMounted: true,
            }}
        >
            <Box sx={styles.box}>
                <Paper elevation={1} sx={styles.paper}>
                    <Stack direction="row" alignItems="center" gap={1}>
                        <IconButton size="small" onClick={onClose}>
                            <CloseIcon />
                        </IconButton>
                        <Typography
                            variant="h6"
                            color="primary"
                            sx={styles.title}
                        >
                            {formatMessage(MESSAGES.newSampling)}
                        </Typography>
                        {currentStep === 1 && (
                            <Button
                                size="small"
                                variant="contained"
                                onClick={handleSubmit}
                                disabled={
                                    !allowConfirm ||
                                    isPipelineActive ||
                                    isFetchingPipeline
                                }
                            >
                                {formatMessage(MESSAGES.launch)}
                            </Button>
                        )}
                        {currentStep === 2 && (
                            <Button
                                size="small"
                                variant="outlined"
                                onClick={handleReset}
                                disabled={isPipelineActive || isLaunchingTask}
                                startIcon={<ArrowBackIcon />}
                            >
                                {formatMessage(MESSAGES.back)}
                            </Button>
                        )}
                        {currentStep === 2 && launchedSamplingSucceeded && (
                            <Button
                                size="small"
                                variant="contained"
                                onClick={handleUseLaunchedSampling}
                                disabled={!canUseLaunchedSampling}
                                startIcon={<CheckIcon />}
                            >
                                {formatMessage(MESSAGES.useThisSampling)}
                            </Button>
                        )}
                    </Stack>
                </Paper>
                <Box position="relative" sx={styles.container}>
                    {isFetchingPipeline && (
                        <LoadingSpinner absolute fixed={false} />
                    )}
                    <Box
                        sx={
                            currentStep !== 1
                                ? styles.containerHidden
                                : undefined
                        }
                    >
                        <PipelineSelect
                            planning={planning}
                            selectedPipelineId={selectedPipelineId}
                            handleChangePipeline={handleChangePipeline}
                            pipeline={pipeline}
                            parameterValues={parameterValues}
                            setParameterValues={setParameterValues}
                            setAllowConfirm={setAllowConfirm}
                            levelTypes={levelTypes}
                            taskStatus={taskStatus ?? 'QUEUED'}
                            taskId={taskId}
                        />
                    </Box>
                    <Box
                        sx={
                            currentStep !== 2
                                ? styles.containerHidden
                                : undefined
                        }
                    >
                        {launchedSampling && mismatch && (
                            <Alert severity="warning" sx={styles.alert}>
                                {formatMismatch(
                                    formatMessage,
                                    launchedSampling.id,
                                    mismatch,
                                )}
                            </Alert>
                        )}
                        <PipelineInfos
                            error={error}
                            taskLogs={taskLogs}
                            isFetchingTaskLogs={isFetchingTaskLogs}
                            isPipelineActive={isPipelineActive}
                            taskId={taskId}
                        />
                    </Box>
                </Box>
            </Box>
        </Drawer>
    );
};

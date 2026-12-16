import React, { FunctionComponent, useState } from 'react';
import Alert from '@mui/lab/Alert';
import Box from '@mui/material/Box/Box';
import Grid from '@mui/material/Grid/Grid';

import { LoadingSpinner, useGoBack, useSafeIntl } from 'bluesquare-components';
import { UseQueryResult } from 'react-query';
import { MainWrapper } from 'Iaso/components/MainWrapper';

import { PiiRestrictedBanner } from 'Iaso/components/PiiRestrictedBanner';
import { baseUrls } from 'Iaso/constants/urls';
import { getRequest } from 'Iaso/libs/Api';
import { useSnackQuery } from 'Iaso/libs/apiHooks';
import {
    ParamsWithAccountId,
    useParamsObject,
} from 'Iaso/routing/hooks/useParamsObject';
import { SxStyles } from 'Iaso/types/general';
import TopBar from '../../components/nav/TopBarComponent';
import { useGetEntityFields } from '../entities/hooks/useGetEntityFields';
import { Descriptor } from './components/InstanceFileContentRich';
import SpeedDialInstance from './components/SpeedDialInstance';
import { SubmissionContent } from './components/SubmissionContent/SubmissionContent';
import { SubmissionHeader } from './components/SubmissionHeader/SubmissionHeader';
import { EntityCard } from './components/SubmissionRail/EntityCard';
import { SubmissionRail } from './components/SubmissionRail/SubmissionRail';
import { useSubmissionValidation } from './components/ValidationWorkflow/useSubmissionValidation';
import { useGetInstance } from './hooks/requests/useGetInstance';
import {
    ReassignInstancePayload,
    useReassignInstance,
} from './hooks/useReassignInstance';
import MESSAGES from './messages';
import { Instance } from './types/instance';

type Logs = {
    list: any[];
};

// TODO Move in hooks or remove
export const useGetInstanceLogs = (
    instanceId: string | undefined,
): UseQueryResult<Logs, Error> => {
    return useSnackQuery<Logs, Error>(
        ['instance', instanceId, 'logs'],
        () =>
            getRequest(
                `/api/logs/?objectId=${instanceId}&order=-created_at&contentType=iaso.instance`,
            ),
        undefined,
        {
            enabled: Boolean(instanceId),
            retry: false,
        },
    );
};

const styles = {
    root: {
        backgroundColor: theme => theme.palette.primary.background,
        padding: 4,
    },
} satisfies SxStyles;

/**
 * Title of the page, e.g. "Submission: Facture · FAC-2026-0412 · CS Kimpese".
 * The reference of the submission (values of the form's label keys) comes with
 * the validation data, shared with the header through the query cache.
 */
const useSubmissionTitle = (instance?: Instance): string => {
    const { formatMessage } = useSafeIntl();
    const { data: validationData } = useSubmissionValidation(instance?.id);
    if (!instance) {
        return '';
    }
    return [
        `${formatMessage(MESSAGES.submission)}: ${instance.form_name}`,
        validationData?.display_name,
        instance.org_unit?.name,
    ]
        .filter(Boolean)
        .join(' · ');
};

const InstanceDetails: FunctionComponent = () => {
    const [showDial, setShowDial] = useState(true);

    const { mutateAsync: reassignInstance, isLoading: isReassigning } =
        useReassignInstance<ReassignInstancePayload>();

    const { formatMessage } = useSafeIntl();
    const goBack = useGoBack(baseUrls.instances);

    const params = useParamsObject(
        baseUrls.instanceDetail,
    ) as ParamsWithAccountId & {
        instanceId: string;
    };
    const { instanceId } = params;
    const { data: currentInstance, isLoading: isLoadingInstance } =
        useGetInstance(instanceId);
    const { isLoading: isLoadingEntityFields, fields: entityFields } =
        useGetEntityFields(currentInstance?.entity);
    const isLoading =
        isReassigning ||
        isLoadingInstance ||
        (currentInstance?.entity && isLoadingEntityFields);

    // not showing history link in submission detail if there is only one version/log
    // in the future. add this info directly in the instance api to not make another call;
    const { data: instanceLogsDetails } = useGetInstanceLogs(instanceId);
    const showHistoryLink = (instanceLogsDetails?.list?.length || 0) > 1;

    const title = useSubmissionTitle(currentInstance);

    return (
        <Box component="section" sx={{ position: 'relative' }}>
            <TopBar title={title} displayBackButton goBack={goBack} />
            {isLoading && <LoadingSpinner />}
            {currentInstance && !isLoading && (
                <>
                    {currentInstance.can_user_modify && showDial && (
                        <SpeedDialInstance
                            currentInstance={currentInstance}
                            reassignInstance={reassignInstance}
                        />
                    )}
                    <MainWrapper sx={styles.root}>
                        <PiiRestrictedBanner
                            show={
                                (currentInstance.hidden_fields ?? []).length > 0
                            }
                            sx={{ mb: 3 }}
                        />
                        <SubmissionHeader
                            currentInstance={currentInstance}
                            showHistoryLink={showHistoryLink}
                        />
                        <Grid container spacing={3}>
                            <Grid xs={12} md={8} lg={9} item>
                                <SubmissionContent
                                    formDescriptor={
                                        currentInstance.form_descriptor as Descriptor
                                    }
                                    instanceData={currentInstance.file_content}
                                    files={currentInstance.files ?? []}
                                    summaryFields={
                                        currentInstance.summary_fields
                                    }
                                    hiddenFields={currentInstance.hidden_fields}
                                />
                            </Grid>

                            <Grid xs={12} md={4} lg={3} item>
                                {currentInstance.deleted && (
                                    <Alert severity="warning" sx={{ mb: 4 }}>
                                        {formatMessage(
                                            MESSAGES.warningSoftDeleted,
                                        )}
                                        <br />
                                        {formatMessage(
                                            MESSAGES.warningSoftDeletedExport,
                                        )}
                                        <br />
                                        {formatMessage(
                                            MESSAGES.warningSoftDeletedDerived,
                                        )}
                                        <br />
                                    </Alert>
                                )}
                                {currentInstance && currentInstance.entity && (
                                    <EntityCard
                                        entity={currentInstance.entity}
                                        fields={entityFields}
                                        withLinkToEntity
                                    />
                                )}
                                <SubmissionRail
                                    currentInstance={currentInstance}
                                    showValidation={
                                        params.isValidating === 'true'
                                    }
                                    onLightBoxToggled={open =>
                                        setShowDial(!open)
                                    }
                                />
                            </Grid>
                        </Grid>
                    </MainWrapper>
                </>
            )}
        </Box>
    );
};

export default InstanceDetails;

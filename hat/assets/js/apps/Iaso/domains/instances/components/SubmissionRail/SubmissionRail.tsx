import React, { FunctionComponent } from 'react';
import EditOutlinedIcon from '@mui/icons-material/EditOutlined';
import FileDownloadIcon from '@mui/icons-material/FileDownload';
import ImageOutlinedIcon from '@mui/icons-material/ImageOutlined';
import LockOpenOutlinedIcon from '@mui/icons-material/LockOpenOutlined';
import LockOutlinedIcon from '@mui/icons-material/LockOutlined';
import PlaceOutlinedIcon from '@mui/icons-material/PlaceOutlined';
import RuleOutlinedIcon from '@mui/icons-material/RuleOutlined';
import Box from '@mui/material/Box/Box';
import { useSafeIntl } from 'bluesquare-components';
import { getInstancesFilesList } from 'Iaso/domains/instances/utils';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import MESSAGES from '../../messages';
import { Instance } from '../../types/instance';
import InstanceDetailsChangeRequests from '../InstanceDetailsChangeRequests';
import { InstanceDetailsExportRequestsContent } from '../InstanceDetailsExportRequests';
import InstanceDetailsLocation from '../InstanceDetailsLocation';
import { InstanceDetailsLocksHistoryContent } from '../InstanceDetailsLocksHistory';
import InstancesFilesList from '../InstancesFilesListComponent';
import { InstanceValidationContent } from '../ValidationWorkflow/InstanceValidationWidgetPaper';
import { KvRow } from './InfoRow';
import { RailRow } from './RailRow';
import { ReferenceSubmissionRow } from './ReferenceSubmissionRow';
import { useValidationRailRow } from './useValidationRailRow';

type Props = {
    currentInstance: Instance;
    showValidation?: boolean;
    onLightBoxToggled: (open: boolean) => void;
};

/**
 * Left rail of the submission detail page. Every row is collapsed by default,
 * each showing enough of a summary that the user can tell whether it is worth
 * opening.
 */
export const SubmissionRail: FunctionComponent<Props> = ({
    currentInstance,
    showValidation = false,
    onLightBoxToggled,
}) => {
    const { formatMessage } = useSafeIntl();
    const validation = useValidationRailRow(currentInstance, showValidation);

    const fileCount = currentInstance.files?.length ?? 0;
    const changeRequestCount = currentInstance.change_requests?.length ?? 0;
    const exportStatusCount = currentInstance.export_statuses?.length ?? 0;
    const isLocked = currentInstance.is_locked;

    return (
        <>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                <RailRow
                    icon={<RuleOutlinedIcon fontSize="small" />}
                    tone={validation.tone}
                    defaultExpanded={validation.defaultExpanded}
                    label={formatMessage(MESSAGES.validation)}
                    state={validation.state}
                >
                    <InstanceValidationContent
                        currentInstanceId={currentInstance.id}
                        workflowName={currentInstance.workflow?.name}
                    />
                </RailRow>
                <RailRow
                    icon={<PlaceOutlinedIcon fontSize="small" />}
                    tone="info"
                    label={formatMessage(MESSAGES.location)}
                    state={currentInstance.org_unit?.name}
                >
                    <InstanceDetailsLocation
                        currentInstance={currentInstance}
                        FieldComponent={KvRow}
                        mapHeight={190}
                    />
                </RailRow>

                <ReferenceSubmissionRow currentInstance={currentInstance} />

                {fileCount > 0 && (
                    <RailRow
                        icon={<ImageOutlinedIcon fontSize="small" />}
                        tone="info"
                        label={formatMessage(MESSAGES.files)}
                        state={formatMessage(
                            MESSAGES.filesCount,
                            numericValues({ count: fileCount }),
                        )}
                    >
                        <InstancesFilesList
                            fetchDetails={false}
                            instanceDetail={currentInstance}
                            files={getInstancesFilesList([currentInstance])}
                            onLightBoxToggled={onLightBoxToggled}
                        />
                    </RailRow>
                )}

                {changeRequestCount > 0 && (
                    <RailRow
                        icon={<EditOutlinedIcon fontSize="small" />}
                        tone="warning"
                        label={formatMessage(MESSAGES.changeRequests)}
                        state={`${changeRequestCount}`}
                    >
                        <InstanceDetailsChangeRequests
                            currentInstance={currentInstance}
                            disabled={currentInstance.deleted}
                        />
                    </RailRow>
                )}

                <RailRow
                    icon={<FileDownloadIcon fontSize="small" />}
                    label={formatMessage(MESSAGES.exportRequests)}
                    state={
                        exportStatusCount > 0
                            ? `${exportStatusCount}`
                            : formatMessage(MESSAGES.none)
                    }
                >
                    <InstanceDetailsExportRequestsContent
                        currentInstance={currentInstance}
                    />
                </RailRow>

                <RailRow
                    icon={
                        isLocked ? (
                            <LockOutlinedIcon fontSize="small" />
                        ) : (
                            <LockOpenOutlinedIcon fontSize="small" />
                        )
                    }
                    tone={isLocked ? 'warning' : 'success'}
                    label={formatMessage(MESSAGES.locks)}
                    state={formatMessage(
                        isLocked
                            ? MESSAGES.lockedState
                            : MESSAGES.unlockedState,
                    )}
                >
                    <InstanceDetailsLocksHistoryContent
                        currentInstance={currentInstance}
                    />
                </RailRow>
            </Box>
        </>
    );
};

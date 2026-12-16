import React, { FunctionComponent } from 'react';

import { LoadingSpinner } from 'bluesquare-components';
import { UseMutateAsyncFunction } from 'react-query';
import {
    useCheckUserHasWritePermissionOnOrgunit,
    useCurrentUser,
} from '../../../utils/usersUtils';
import { useGetEnketoUrl } from '../../registry/hooks/useGetEnketoUrl';
import { userHasPermission } from '../../users/utils';
import {
    useDeleteInstance,
    useRestoreInstance,
} from '../hooks/requests/useDeleteInstance';
import {
    useBaseActions,
    useDeleteAction,
    useEditLocationWithGpsAction,
    useEnketoAction,
    useLockAction,
} from '../hooks/speedDialActions';
import { SpeedDialAction } from '../hooks/speedDialActions';
import { useGetFormDefForInstance } from '../hooks/speeddials';
import { ReassignInstancePayload } from '../hooks/useReassignInstance';
import { Instance } from '../types/instance';
import SpeedDialInstanceActions from './SpeedDialInstanceActions';

type Props = {
    currentInstance: Instance;
    reassignInstance: UseMutateAsyncFunction<
        unknown,
        unknown,
        ReassignInstancePayload,
        unknown
    >;
};

const SpeedDialInstance: FunctionComponent<Props> = props => {
    const {
        currentInstance,
        currentInstance: { form_id: formId },
        reassignInstance,
    } = props;
    const { data: formDef } = useGetFormDefForInstance(formId);
    const currentUser = useCurrentUser();
    const hasUpdateSubmissionPermission = userHasPermission(
        'iaso_update_submission',
        currentUser,
    );

    const {
        org_unit: orgUnit,
        latitude: formLat,
        longitude: formLong,
        altitude: formAltitude,
    } = currentInstance ?? {};

    const hasOrgUnitPermission = useCheckUserHasWritePermissionOnOrgunit(
        orgUnit?.org_unit_type_id,
    );
    const isGpsEqual =
        hasOrgUnitPermission !== null &&
        formLat !== null &&
        formLong !== null &&
        formAltitude !== null &&
        formLat === orgUnit?.latitude &&
        formLong === orgUnit?.longitude &&
        formAltitude === orgUnit?.altitude;

    const baseActions = useBaseActions(
        currentInstance,
        reassignInstance,
        formDef,
    );

    const editLocationWithInstanceGps =
        useEditLocationWithGpsAction(currentInstance);

    const deleteRestore = useDeleteAction(currentInstance);

    const lockAction = useLockAction(currentInstance);

    const enketoAction = useEnketoAction(currentInstance);

    const { mutate: softDeleteInstance, isLoading: isDeleting } =
        useDeleteInstance();
    const { mutate: restoreInstance, isLoading: isRestoring } =
        useRestoreInstance();
    const getEnketoUrl = useGetEnketoUrl(window.location.href, currentInstance);
    const onActionSelected = (action: SpeedDialAction) => {
        if (currentInstance) {
            if (action.id === 'instanceEditAction') {
                getEnketoUrl();
            }
            if (action.id === 'instanceDeleteAction') {
                softDeleteInstance(currentInstance.id);
            }
            if (action.id === 'instanceRestoreAction') {
                restoreInstance(currentInstance.id);
            }
        }
    };

    const actions = [...baseActions, deleteRestore];

    if (!isGpsEqual && hasOrgUnitPermission) {
        actions.unshift(editLocationWithInstanceGps);
    }

    actions.unshift(lockAction, enketoAction);

    return currentInstance?.can_user_modify && hasUpdateSubmissionPermission ? (
        <>
            {(isDeleting || isRestoring) && <LoadingSpinner />}
            <SpeedDialInstanceActions
                actions={actions}
                onActionSelected={action => onActionSelected(action)}
            />
        </>
    ) : null;
};

export default SpeedDialInstance;

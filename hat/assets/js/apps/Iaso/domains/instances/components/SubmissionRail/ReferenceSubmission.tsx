import React, { FunctionComponent, useState } from 'react';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { ConfirmCancelModal, useSafeIntl } from 'bluesquare-components';
import InputComponent from 'Iaso/components/forms/InputComponent';
import { useSaveOrgUnit } from 'Iaso/domains/orgUnits/hooks';
import { userHasPermission } from 'Iaso/domains/users/utils';
import { SxStyles } from 'Iaso/types/general';
import {
    hasFeatureFlag,
    SHOW_LINK_INSTANCE_REFERENCE,
} from 'Iaso/utils/featureFlags';
import { SUBMISSIONS_UPDATE } from 'Iaso/utils/permissions';
import {
    useCheckUserHasWritePermissionOnOrgunit,
    useCurrentUser,
} from 'Iaso/utils/usersUtils';
import { REFERENCE_FLAG_CODE, REFERENCE_UNFLAG_CODE } from '../../constants';
import MESSAGES from '../../messages';
import { Instance } from '../../types/instance';

const styles: SxStyles = {
    confirmTitle: { fontSize: 16, fontWeight: 500, lineHeight: 1.4 },
};

/**
 * Whether the reference submission row applies to this submission. Same rule as
 * the link button of the submissions list (ActionTableColumnComponent).
 */
export const useHasReferenceSubmission = (instance: Instance): boolean => {
    const currentUser = useCurrentUser();
    return (
        hasFeatureFlag(currentUser, SHOW_LINK_INSTANCE_REFERENCE) &&
        instance.is_instance_of_reference_form &&
        Boolean(instance.org_unit)
    );
};

type Props = {
    currentInstance: Instance;
};

/**
 * Flag the submission as the reference submission of its org unit, or remove
 * that flag. Only for the submissions of a reference form of the org unit type.
 */
export const ReferenceSubmissionContent: FunctionComponent<Props> = ({
    currentInstance,
}) => {
    const { formatMessage } = useSafeIntl();
    const currentUser = useCurrentUser();
    const { org_unit: orgUnit } = currentInstance;
    const canEditOrgUnit = useCheckUserHasWritePermissionOnOrgunit(
        orgUnit?.org_unit_type_id,
    );

    const { mutate: saveOrgUnit, isLoading } = useSaveOrgUnit(undefined, [
        'instance',
    ]);
    const canChange =
        canEditOrgUnit &&
        userHasPermission(SUBMISSIONS_UPDATE, currentUser) &&
        currentInstance.can_user_modify &&
        !currentInstance.deleted;

    const [pendingAction, setPendingAction] = useState<
        typeof REFERENCE_FLAG_CODE | typeof REFERENCE_UNFLAG_CODE | undefined
    >();
    const closeDialog = () => setPendingAction(undefined);

    return (
        <Box>
            <InputComponent
                type="checkbox"
                keyValue="isReferenceInstance"
                value={currentInstance.is_reference_instance}
                disabled={!canChange || isLoading}
                labelString={formatMessage(MESSAGES.useAsReferenceSubmission, {
                    orgUnit: orgUnit?.name ?? '',
                })}
                onChange={(_key, checked) =>
                    setPendingAction(
                        checked ? REFERENCE_FLAG_CODE : REFERENCE_UNFLAG_CODE,
                    )
                }
            />
            {pendingAction && (
                <ConfirmCancelModal
                    open
                    onClose={closeDialog}
                    closeDialog={closeDialog}
                    onCancel={closeDialog}
                    onConfirm={() =>
                        saveOrgUnit({
                            id: orgUnit.id,
                            reference_instance_id: currentInstance.id,
                            reference_instance_action: pendingAction,
                        })
                    }
                    id="reference-submission-confirm"
                    dataTestId="reference-submission-confirm-modal"
                    maxWidth="xs"
                    titleMessage={
                        <Typography component="span" sx={styles.confirmTitle}>
                            {formatMessage(
                                pendingAction === REFERENCE_FLAG_CODE
                                    ? MESSAGES.linkOrgUnitToInstanceReferenceTitle
                                    : MESSAGES.linkOffOrgUnitToInstanceReferenceTitle,
                            )}
                        </Typography>
                    }
                    confirmMessage={MESSAGES.confirm}
                    cancelMessage={MESSAGES.cancel}
                >
                    <Typography variant="body2" color="text.secondary">
                        {formatMessage(
                            MESSAGES.linkOrgUnitToInstanceReferenceWarning,
                        )}
                    </Typography>
                </ConfirmCancelModal>
            )}
        </Box>
    );
};

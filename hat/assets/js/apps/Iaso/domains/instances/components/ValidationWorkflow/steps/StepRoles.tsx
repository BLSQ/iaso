import React, { FunctionComponent } from 'react';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../../messages';
import { numericValues } from '../../../utils/intl';
import { ValidationStep } from './validationStepsUtils';

/** Who can complete a step not done yet, e.g. "Validateur DRSP — 4 users" */
export const StepRoles: FunctionComponent<{ step: ValidationStep }> = ({
    step,
}) => {
    const { formatMessage } = useSafeIntl();
    const roles = step.item.required_roles ?? [];
    if (roles.length === 0) {
        return null;
    }
    return (
        <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.25 }}>
            {roles
                .map(role =>
                    formatMessage(MESSAGES.roleUserCount, {
                        role: role.name,
                        ...numericValues({ count: role.user_count }),
                    }),
                )
                .join(', ')}
        </Typography>
    );
};

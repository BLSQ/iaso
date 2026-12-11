import React, { FunctionComponent } from 'react';
import DeleteIcon from '@mui/icons-material/Delete';
import Box from '@mui/material/Box/Box';
import IconButton from '@mui/material/IconButton/IconButton';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { isEmpty } from 'lodash';

import { Legend } from '../../../components/LegendBuilder/Legend';
import {
    AddLegendDialog,
    EditLegendDialog,
} from '../../../components/LegendBuilder/LegendBuilderDialog';
import MESSAGES from '../messages';
import { FormDataType } from '../types/forms';

type FormFormProps = {
    currentForm: FormDataType;
    setFieldValue: (key: string, value: any) => void;
};

export const FormLegendInput: FunctionComponent<FormFormProps> = ({
    currentForm,
    setFieldValue,
}) => {
    const { formatMessage } = useSafeIntl();
    if (currentForm.legend_threshold?.value === undefined) {
        return null;
    }
    const threshold = currentForm.legend_threshold.value;
    const hasLegend = !isEmpty(threshold);
    return (
        <Box
            p={2}
            border={1}
            borderColor="divider"
            borderRadius={1}
            data-testid="form-legend-input"
        >
            <Box
                display="flex"
                alignItems="center"
                justifyContent="space-between"
                gap={2}
            >
                <Box>
                    <Typography variant="body2">
                        {formatMessage(MESSAGES.mapLegend)}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                        {formatMessage(MESSAGES.mapLegendInfo)}
                    </Typography>
                </Box>
                <Box display="flex" alignItems="center">
                    {hasLegend ? (
                        <>
                            <EditLegendDialog
                                iconProps={{}}
                                titleMessage={MESSAGES.edit}
                                threshold={threshold}
                                onConfirm={newThreshold =>
                                    setFieldValue(
                                        'legend_threshold',
                                        newThreshold,
                                    )
                                }
                            />
                            <IconButton
                                size="small"
                                onClick={() =>
                                    setFieldValue('legend_threshold', null)
                                }
                            >
                                <DeleteIcon />
                            </IconButton>
                        </>
                    ) : (
                        <AddLegendDialog
                            iconProps={{}}
                            titleMessage={MESSAGES.createLegend}
                            onConfirm={newThreshold =>
                                setFieldValue('legend_threshold', newThreshold)
                            }
                        />
                    )}
                </Box>
            </Box>
            {hasLegend && (
                <Box mt={2}>
                    <Legend threshold={threshold} />
                </Box>
            )}
        </Box>
    );
};

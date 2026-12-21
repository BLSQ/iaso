import React, { FunctionComponent } from 'react';
import Box from '@mui/material/Box/Box';
import { SxStyles } from 'Iaso/types/general';
import { StepContent } from './StepContent';
import { MARKER_SIZE, StepMarker } from './StepMarker';
import { ValidationStep } from './validationStepsUtils';

type Props = {
    instanceId: number;
    steps: ValidationStep[];
};

const styles: SxStyles = {
    list: { listStyle: 'none', p: 0, m: 0 },
    step: { display: 'flex', gap: 1.5 },
    markerColumn: {
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        flex: `0 0 ${MARKER_SIZE}px`,
    },
    connector: { width: 2, flex: 1, minHeight: 16, my: 0.5 },
};

/**
 * The validation steps of the latest version of the submission, as a vertical
 * chain: last step at the top, first step at the bottom.
 */
export const ValidationSteps: FunctionComponent<Props> = ({
    instanceId,
    steps,
}) => (
    <Box component="ol" sx={styles.list}>
        {steps.map((step, index) => {
            const stepBelow = steps[index + 1];
            return (
                <Box
                    component="li"
                    key={`${step.item.type}-${step.item.id}`}
                    sx={styles.step}
                >
                    <Box sx={styles.markerColumn}>
                        <StepMarker step={step} />
                        {stepBelow && (
                            // green once the step below is approved
                            <Box
                                sx={{
                                    ...styles.connector,
                                    bgcolor:
                                        stepBelow.state === 'approved'
                                            ? 'success.main'
                                            : 'grey.300',
                                }}
                            />
                        )}
                    </Box>
                    <StepContent step={step} instanceId={instanceId} />
                </Box>
            );
        })}
    </Box>
);

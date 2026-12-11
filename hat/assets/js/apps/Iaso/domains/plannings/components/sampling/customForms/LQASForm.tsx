import React, { FC, useCallback, useEffect, useRef } from 'react';
import Paper from '@mui/material/Paper/Paper';
import Stack from '@mui/material/Stack/Stack';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import InputComponent from 'Iaso/components/forms/InputComponent';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import { SxStyles } from 'Iaso/types/general';
import { updateArrayAtIndex } from 'Iaso/utils/arrays';
import MESSAGES from '../../../messages';
import { LevelOrgUnitType } from '../../orgUnitLevels/types';
import { Criteria } from '../types';
import { getDefaultLqasParameters } from '../utils';
import { useGetCriteriaOptions } from './constants';

const styles = {
    paper: {
        bgcolor: 'grey.200',
        p: 2,
        borderRadius: 2,
        mt: 2,
    },
    levelCard: {
        p: 2,
        borderRadius: 2,
        '&:not(:first-of-type)': { mt: 2 },
    },
    typeName: {
        fontWeight: 'bold',
    },
    quantity: {
        width: 120,
        flexShrink: 0,
    },
    criteria: {
        flex: 1,
    },
} satisfies SxStyles;

export type ParameterValues = {
    sampling_name?: string;
    org_unit_type_quantities: (number | undefined)[];
    org_unit_type_sequence_identifiers: (number | undefined)[];
    org_unit_type_exceptions: string[];
    org_unit_type_criteria: Criteria[];
};

type Props = {
    levelTypes: LevelOrgUnitType[][];
    parameterValues?: Partial<ParameterValues>;
    handleParameterChange: (parameterName: string, value: any) => void;
    setAllowConfirm: (allowConfirm: boolean) => void;
};

const getLevelTypesKey = (levelTypes: LevelOrgUnitType[][]): string =>
    levelTypes.map(types => types.map(type => type.id).join(',')).join('|');

const isFilled = (
    levelTypes: LevelOrgUnitType[][],
    parameterValues?: Partial<ParameterValues>,
): boolean =>
    levelTypes.length > 0 &&
    levelTypes.every(
        (_, index) =>
            parameterValues?.org_unit_type_sequence_identifiers?.[index] !==
                undefined &&
            (parameterValues?.org_unit_type_quantities?.[index] ?? 0) > 0,
    );

export const LQASForm: FC<Props> = ({
    levelTypes,
    parameterValues,
    handleParameterChange,
    setAllowConfirm,
}) => {
    const { formatMessage } = useSafeIntl();
    const criteriaOptions = useGetCriteriaOptions();

    // Levels come from the planning: reset the parameters when they change or were cleared by a pipeline change.
    const isInitialized = Boolean(
        parameterValues?.org_unit_type_sequence_identifiers,
    );
    const levelTypesKey = getLevelTypesKey(levelTypes);
    const initializedLevelTypesKey = useRef<string>();
    useEffect(() => {
        if (
            isInitialized &&
            initializedLevelTypesKey.current === levelTypesKey
        ) {
            return;
        }
        initializedLevelTypesKey.current = levelTypesKey;
        Object.entries(getDefaultLqasParameters(levelTypes)).forEach(
            ([parameterName, value]) =>
                handleParameterChange(parameterName, value),
        );
    }, [isInitialized, levelTypesKey, levelTypes, handleParameterChange]);

    useEffect(() => {
        setAllowConfirm(isFilled(levelTypes, parameterValues));
    }, [levelTypes, parameterValues, setAllowConfirm]);

    const handleNumberChange = useCallback(
        (
            parameterName:
                | 'org_unit_type_sequence_identifiers'
                | 'org_unit_type_quantities',
            index: number,
            value?: string,
        ) =>
            handleParameterChange(
                parameterName,
                updateArrayAtIndex(
                    index,
                    value ? Number(value) : undefined,
                    parameterValues?.[parameterName] ?? [],
                ),
            ),
        [parameterValues, handleParameterChange],
    );

    return (
        <Paper elevation={0} sx={styles.paper}>
            <Typography variant="body2" color="text.secondary" mb={2}>
                {formatMessage(MESSAGES.samplingLevelsFollowPlanning)}
            </Typography>
            {React.Children.toArray(
                levelTypes.map((types, index) => (
                    <Paper elevation={0} sx={styles.levelCard}>
                        <Typography variant="subtitle2" color="primary">
                            {formatMessage(
                                MESSAGES.levelNumber,
                                numericValues({ number: index + 1 }),
                            )}
                        </Typography>
                        {types.length === 0 && (
                            <Typography color="error" variant="body2">
                                {formatMessage(
                                    MESSAGES.samplingLevelWithoutType,
                                )}
                            </Typography>
                        )}
                        {types.length === 1 && (
                            <Typography sx={styles.typeName}>
                                {types[0].name}
                            </Typography>
                        )}
                        {types.length > 1 && (
                            <InputComponent
                                type="select"
                                required
                                clearable={false}
                                keyValue={`org_unit_type_sequence_identifiers_${index}`}
                                value={
                                    parameterValues
                                        ?.org_unit_type_sequence_identifiers?.[
                                        index
                                    ]
                                }
                                onChange={(_, value) =>
                                    handleNumberChange(
                                        'org_unit_type_sequence_identifiers',
                                        index,
                                        value,
                                    )
                                }
                                options={types.map(type => ({
                                    value: type.id,
                                    label: type.name,
                                }))}
                                labelString={formatMessage(
                                    MESSAGES.sampledOrgUnitType,
                                )}
                            />
                        )}
                        <Stack direction="row" gap={1} mt={1}>
                            <Stack sx={styles.criteria}>
                                <InputComponent
                                    type="select"
                                    disabled
                                    clearable={false}
                                    keyValue={`org_unit_type_criteria_${index}`}
                                    value={
                                        parameterValues
                                            ?.org_unit_type_criteria?.[index]
                                    }
                                    onChange={() => null}
                                    options={criteriaOptions}
                                    labelString={formatMessage(
                                        MESSAGES.criteria,
                                    )}
                                />
                            </Stack>
                            <Stack sx={styles.quantity}>
                                <InputComponent
                                    type="number"
                                    required
                                    min={1}
                                    keyValue={`org_unit_type_quantities_${index}`}
                                    value={
                                        parameterValues
                                            ?.org_unit_type_quantities?.[index]
                                    }
                                    onChange={(_, value) =>
                                        handleNumberChange(
                                            'org_unit_type_quantities',
                                            index,
                                            value,
                                        )
                                    }
                                    labelString={formatMessage(
                                        MESSAGES.quantity,
                                    )}
                                />
                            </Stack>
                        </Stack>
                    </Paper>
                )),
            )}
        </Paper>
    );
};

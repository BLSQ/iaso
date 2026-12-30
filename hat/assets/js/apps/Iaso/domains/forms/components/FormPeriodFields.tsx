import React, { FunctionComponent } from 'react';
import Grid from '@mui/material/Grid';
import { InputWithInfos, useSafeIntl } from 'bluesquare-components';
import InputComponent from '../../../components/forms/InputComponent';
import {
    NO_PERIOD,
    periodTypeOptionsWithNoPeriod,
} from '../../periods/constants';
import MESSAGES from '../messages';
import { FormValues } from '../types/forms';
import { hasPeriod } from '../utils';

const DEFAULT_PERIODS_ALLOWED = 3;

const PERIODS_INPUT_OPTIONS = {
    min: 0,
    decimalScale: 0,
    showInfo: false,
};

type Props = {
    values: FormValues;
    setFieldValue: (key: string, value: any) => void;
    getErrors: (key: string) => string[];
    savedValues: FormValues;
};

export const FormPeriodFields: FunctionComponent<Props> = ({
    values,
    setFieldValue,
    getErrors,
    savedValues,
}) => {
    const { formatMessage } = useSafeIntl();
    const formHasPeriod = hasPeriod(values.period_type);

    const handlePeriodTypeChange = (value?: string | null) => {
        if (!hasPeriod(value)) {
            setFieldValue('single_per_period', false);
            setFieldValue('periods_before_allowed', 0);
            setFieldValue('periods_after_allowed', 0);
            setFieldValue('promptness_grace_period_days', null);
            setFieldValue('track_promptness', false);
            setFieldValue('period_type', null);
            return;
        }
        if (!formHasPeriod) {
            const savedHasPeriod = hasPeriod(savedValues.period_type);
            setFieldValue(
                'single_per_period',
                Boolean(savedValues.single_per_period),
            );
            setFieldValue(
                'periods_before_allowed',
                savedHasPeriod
                    ? savedValues.periods_before_allowed
                    : DEFAULT_PERIODS_ALLOWED,
            );
            setFieldValue(
                'periods_after_allowed',
                savedHasPeriod
                    ? savedValues.periods_after_allowed
                    : DEFAULT_PERIODS_ALLOWED,
            );
            if (savedHasPeriod) {
                setFieldValue('track_promptness', savedValues.track_promptness);
                setFieldValue(
                    'promptness_grace_period_days',
                    savedValues.promptness_grace_period_days ?? null,
                );
            }
        }
        setFieldValue('period_type', value);
    };

    const handlePeriodsAllowedChange = (key: string, value?: number | string) =>
        setFieldValue(key, value === '' || value == null ? null : value);

    return (
        <>
            <Grid xs={12} md={6} item>
                <InputComponent
                    keyValue="period_type"
                    onChange={(_key, value) => handlePeriodTypeChange(value)}
                    value={values.period_type || NO_PERIOD}
                    errors={getErrors('period_type')}
                    type="select"
                    clearable={formHasPeriod}
                    options={periodTypeOptionsWithNoPeriod}
                    label={MESSAGES.periodType}
                />
            </Grid>
            {formHasPeriod && (
                <>
                    <Grid xs={12} md={4} item>
                        <InputWithInfos
                            infos={formatMessage(MESSAGES.singlePerPeriodInfo)}
                        >
                            <InputComponent
                                keyValue="single_per_period"
                                dataTestId="single_per_period"
                                onChange={(key, value) =>
                                    setFieldValue(key, value === 'true')
                                }
                                value={
                                    values.single_per_period ? 'true' : 'false'
                                }
                                errors={getErrors('single_per_period')}
                                type="select"
                                options={[
                                    {
                                        label: formatMessage(MESSAGES.yes),
                                        value: 'true',
                                    },
                                    {
                                        label: formatMessage(MESSAGES.no),
                                        value: 'false',
                                    },
                                ]}
                                label={MESSAGES.singlePerPeriod}
                            />
                        </InputWithInfos>
                    </Grid>
                    <Grid xs={12} md={4} item>
                        <InputComponent
                            keyValue="periods_before_allowed"
                            onChange={handlePeriodsAllowedChange}
                            value={values.periods_before_allowed ?? undefined}
                            errors={getErrors('periods_before_allowed')}
                            type="number"
                            numberInputOptions={PERIODS_INPUT_OPTIONS}
                            label={MESSAGES.periodsBeforeAllowed}
                            required
                        />
                    </Grid>
                    <Grid xs={12} md={4} item>
                        <InputComponent
                            keyValue="periods_after_allowed"
                            onChange={handlePeriodsAllowedChange}
                            value={values.periods_after_allowed ?? undefined}
                            errors={getErrors('periods_after_allowed')}
                            type="number"
                            numberInputOptions={PERIODS_INPUT_OPTIONS}
                            label={MESSAGES.periodsAfterAllowed}
                            required
                        />
                    </Grid>
                </>
            )}
        </>
    );
};

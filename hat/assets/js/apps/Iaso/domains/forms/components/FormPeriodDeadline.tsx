import React, { FunctionComponent } from 'react';
import Grid from '@mui/material/Grid/Grid';
import { InputWithInfos, useSafeIntl } from 'bluesquare-components';
import InputComponent from '../../../components/forms/InputComponent';
import {
    NO_PERIOD,
    periodTypeOptionsWithNoPeriod,
} from '../../periods/constants';
import MESSAGES from '../messages';
import { FormValues } from '../types/forms';
import { FormSectionCard } from './FormSectionCard';
import { FormSubmissionDeadline } from './FormSubmissionDeadline';

const DEFAULT_PERIODS_ALLOWED = 3;

const PERIODS_INPUT_OPTIONS = {
    min: 0,
    decimalScale: 0,
    showInfo: false,
};

const hasPeriod = (periodType?: string | null): boolean =>
    Boolean(periodType) && periodType !== NO_PERIOD;

type Props = {
    values: FormValues;
    setFieldValue: (key: string, value: any) => void;
    getErrors: (key: string) => string[];
    originalSinglePerPeriod: boolean;
    formId?: number;
    savedPromptnessPeriodType?: string | null;
};

export const FormPeriodDeadline: FunctionComponent<Props> = ({
    values,
    setFieldValue,
    getErrors,
    originalSinglePerPeriod,
    formId,
    savedPromptnessPeriodType,
}) => {
    const { formatMessage } = useSafeIntl();
    const formHasPeriod = hasPeriod(values.period_type);

    const setPeriodType = (value: string | null) => {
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
            setFieldValue('single_per_period', originalSinglePerPeriod);
            setFieldValue('periods_before_allowed', DEFAULT_PERIODS_ALLOWED);
            setFieldValue('periods_after_allowed', DEFAULT_PERIODS_ALLOWED);
        }
        setFieldValue('period_type', value);
    };

    const setPeriodsAllowed = (key: string, value?: number | string) =>
        setFieldValue(key, value === '' || value == null ? null : value);

    return (
        <>
            <FormSectionCard
                title={formatMessage(MESSAGES.period)}
                subtitle={formatMessage(MESSAGES.periodInfo)}
            >
                <Grid container spacing={2} alignItems="flex-start">
                    <Grid xs={12} md={6} item>
                        <InputComponent
                            keyValue="period_type"
                            onChange={(_key, value) => setPeriodType(value)}
                            value={values.period_type || NO_PERIOD}
                            errors={getErrors('period_type')}
                            type="select"
                            options={periodTypeOptionsWithNoPeriod}
                            label={MESSAGES.periodType}
                        />
                    </Grid>
                    <Grid xs={12} md={6} item>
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
                                disabled={!formHasPeriod}
                            />
                        </InputWithInfos>
                    </Grid>
                    <Grid xs={12} md={6} item>
                        <InputComponent
                            keyValue="periods_before_allowed"
                            onChange={setPeriodsAllowed}
                            value={values.periods_before_allowed ?? undefined}
                            errors={getErrors('periods_before_allowed')}
                            type="number"
                            numberInputOptions={PERIODS_INPUT_OPTIONS}
                            label={MESSAGES.periodsBeforeAllowed}
                            required
                            disabled={!formHasPeriod}
                            withMarginTop={false}
                        />
                    </Grid>
                    <Grid xs={12} md={6} item>
                        <InputComponent
                            keyValue="periods_after_allowed"
                            onChange={setPeriodsAllowed}
                            value={values.periods_after_allowed ?? undefined}
                            errors={getErrors('periods_after_allowed')}
                            type="number"
                            numberInputOptions={PERIODS_INPUT_OPTIONS}
                            label={MESSAGES.periodsAfterAllowed}
                            required
                            disabled={!formHasPeriod}
                            withMarginTop={false}
                        />
                    </Grid>
                </Grid>
            </FormSectionCard>
            <FormSubmissionDeadline
                values={values}
                setFieldValue={setFieldValue}
                getErrors={getErrors}
                formId={formId}
                savedPromptnessPeriodType={savedPromptnessPeriodType}
                hasPeriod={formHasPeriod}
            />
        </>
    );
};

import React, { FunctionComponent, ReactNode, useMemo } from 'react';
import CheckCircle from '@mui/icons-material/CheckCircle';
import QueryStats from '@mui/icons-material/QueryStats';
import RemoveCircle from '@mui/icons-material/RemoveCircle';
import Schedule from '@mui/icons-material/Schedule';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import FormControlLabel from '@mui/material/FormControlLabel/FormControlLabel';
import Switch from '@mui/material/Switch/Switch';
import Typography from '@mui/material/Typography/Typography';
import { makeRedirectionUrl, Table, useSafeIntl } from 'bluesquare-components';
import { DisplayIfUserHasPerm } from '../../../components/DisplayIfUserHasPerm';
import InputComponent from '../../../components/forms/InputComponent';
import { LinkWithLocationForwardRef } from '../../../components/nav/LinkWithLocationForwardRef';
import { baseUrls } from '../../../constants/urls';
import { SxStyles } from '../../../types/general';
import { COMPLETENESS_STATS } from '../../../utils/permissions';
import { getCurrentPeriodString, useFormatPeriod } from '../../periods/utils';
import { useDeadlinesTableColumns } from '../config';
import { useGetPromptnessDefaultParentId } from '../hooks/useGetPromptnessDefaultParentId';
import MESSAGES from '../messages';
import {
    DEADLINE_DATE_FORMAT,
    getPeriodDeadline,
    getPreviousPeriods,
} from '../promptnessDeadlines';
import { FormValues } from '../types/forms';
import { FormSectionCard } from './FormSectionCard';

const DEADLINES_COUNT = 3;

const DAYS_INPUT_OPTIONS = {
    min: 0,
    decimalScale: 0,
    showArrows: true,
    showInfo: false,
};

const styles: SxStyles = {
    daysRow: {
        display: 'flex',
        alignItems: 'center',
        columnGap: 2,
        mt: 1,
    },
    daysInput: { width: 190, flexShrink: 0 },
    deadlineExample: { flex: 1, minWidth: 0 },
    bordered: {
        mt: 2,
        border: 1,
        borderColor: 'divider',
        borderRadius: 1,
    },
    deadlinesTitle: {
        display: 'block',
        px: 1.5,
        py: 1.5,
        color: 'text.secondary',
        letterSpacing: 1,
    },
    legend: {
        mt: 2,
        border: 1,
        borderColor: 'divider',
        borderRadius: 1,
        display: 'flex',
        flexDirection: 'column',
        gap: 1.5,
        p: 1.5,
    },
    legendItem: {
        display: 'flex',
        alignItems: 'center',
        gap: 1,
        '& svg': { fontSize: 18 },
    },
};

const LegendItem: FunctionComponent<{
    icon: ReactNode;
    color: string;
    label: string;
}> = ({ icon, color, label }) => (
    <Box sx={styles.legendItem}>
        <Box component="span" display="flex" color={color}>
            {icon}
        </Box>
        <Typography variant="body2">{label}</Typography>
    </Box>
);

type Props = {
    values: FormValues;
    setFieldValue: (key: string, value: any) => void;
    getErrors: (key: string) => string[];
    formId?: number;
    hasPeriod: boolean;
    savedPromptnessPeriodType?: string | null;
};

export const FormSubmissionDeadline: FunctionComponent<Props> = ({
    values,
    setFieldValue,
    getErrors,
    formId,
    hasPeriod,
    savedPromptnessPeriodType,
}) => {
    const { formatMessage } = useSafeIntl();
    const formatPeriod = useFormatPeriod();
    const isTracking = hasPeriod && values.track_promptness;
    const days = values.promptness_grace_period_days;
    const previewDays = days ?? 0;
    const canViewPromptness = Boolean(formId && savedPromptnessPeriodType);
    const defaultPromptnessParentId =
        useGetPromptnessDefaultParentId(canViewPromptness);

    const deadlines = useMemo(() => {
        if (!isTracking || !values.period_type) return [];
        return getPreviousPeriods(values.period_type, DEADLINES_COUNT).map(
            period => getPeriodDeadline(period, previewDays),
        );
    }, [isTracking, previewDays, values.period_type]);
    const [latestDeadline] = deadlines;

    const deadlineColumns = useDeadlinesTableColumns();

    const viewPromptness = canViewPromptness && savedPromptnessPeriodType && (
        <DisplayIfUserHasPerm permissions={[COMPLETENESS_STATS]}>
            <Button
                size="small"
                startIcon={<QueryStats />}
                component={LinkWithLocationForwardRef}
                to={makeRedirectionUrl(baseUrls.promptness, {
                    formId,
                    period: getCurrentPeriodString(savedPromptnessPeriodType),
                    parentId: defaultPromptnessParentId,
                })}
            >
                {formatMessage(MESSAGES.viewPromptness)}
            </Button>
        </DisplayIfUserHasPerm>
    );

    return (
        <FormSectionCard
            title={formatMessage(MESSAGES.submissionDeadline)}
            subtitle={formatMessage(MESSAGES.submissionDeadlineInfo)}
            action={viewPromptness}
        >
            <FormControlLabel
                control={
                    <Switch
                        checked={isTracking}
                        disabled={!hasPeriod}
                        onChange={event => {
                            const { checked } = event.target;
                            setFieldValue('track_promptness', checked);
                            if (checked && days == null) {
                                setFieldValue(
                                    'promptness_grace_period_days',
                                    0,
                                );
                            }
                        }}
                        inputProps={
                            {
                                'data-testid': 'track_promptness',
                            } as React.InputHTMLAttributes<HTMLInputElement>
                        }
                    />
                }
                label={formatMessage(MESSAGES.trackPromptness)}
            />
            <Typography variant="body2" color="text.secondary">
                {formatMessage(MESSAGES.trackPromptnessInfo)}
            </Typography>
            <Typography variant="body2" color="text.secondary">
                {formatMessage(MESSAGES.trackPromptnessOffInfo)}
            </Typography>
            {isTracking && (
                <>
                    <Box sx={styles.daysRow}>
                        <Box sx={styles.daysInput}>
                            <InputComponent
                                keyValue="promptness_grace_period_days"
                                onChange={(key, value) =>
                                    setFieldValue(
                                        key,
                                        value === '' || value == null
                                            ? null
                                            : value,
                                    )
                                }
                                value={days ?? undefined}
                                errors={getErrors(
                                    'promptness_grace_period_days',
                                )}
                                type="number"
                                numberInputOptions={DAYS_INPUT_OPTIONS}
                                placeholder=" "
                                label={MESSAGES.daysAfterPeriodEnd}
                                required
                            />
                        </Box>
                        {latestDeadline && (
                            <Typography
                                variant="body2"
                                color="text.secondary"
                                data-testid="deadline-example"
                                sx={styles.deadlineExample}
                            >
                                {formatMessage(MESSAGES.deadlineExample, {
                                    period: formatPeriod(latestDeadline.period),
                                    onTimeUntil:
                                        latestDeadline.onTimeUntil.format(
                                            DEADLINE_DATE_FORMAT,
                                        ),
                                    lateFrom:
                                        latestDeadline.lateFrom.format(
                                            DEADLINE_DATE_FORMAT,
                                        ),
                                })}
                            </Typography>
                        )}
                    </Box>
                    {deadlines.length > 0 && (
                        <>
                            <Box sx={styles.bordered}>
                                <Typography
                                    variant="overline"
                                    sx={styles.deadlinesTitle}
                                >
                                    {formatMessage(MESSAGES.resultingDeadlines)}
                                </Typography>
                                <Table
                                    columns={deadlineColumns}
                                    data={deadlines}
                                    showPagination={false}
                                    showFooter={false}
                                    countOnTop={false}
                                    marginTop={false}
                                    marginBottom={false}
                                    elevation={0}
                                    rowProps={() => ({
                                        'data-testid': 'deadline-row',
                                    })}
                                />
                            </Box>
                            <Box sx={styles.legend}>
                                <LegendItem
                                    icon={<CheckCircle />}
                                    color="success.main"
                                    label={formatMessage(
                                        MESSAGES.onTimeLegend,
                                        { days: `${previewDays}` },
                                    )}
                                />
                                <LegendItem
                                    icon={<Schedule />}
                                    color="warning.main"
                                    label={formatMessage(MESSAGES.lateLegend)}
                                />
                                <LegendItem
                                    icon={<RemoveCircle />}
                                    color="error.main"
                                    label={formatMessage(
                                        MESSAGES.missingLegend,
                                    )}
                                />
                            </Box>
                        </>
                    )}
                </>
            )}
        </FormSectionCard>
    );
};

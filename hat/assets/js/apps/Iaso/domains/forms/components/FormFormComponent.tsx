import React, { FunctionComponent, useMemo } from 'react';
import Box from '@mui/material/Box/Box';
import Grid from '@mui/material/Grid/Grid';
// import Link from '@mui/material/Link/Link';
// import Typography from '@mui/material/Typography/Typography';
// import makeStyles from '@mui/styles/makeStyles/makeStyles';
import { InputWithInfos, useSafeIntl } from 'bluesquare-components';
import { ValidationWorkflowDropdown } from 'Iaso/components/validationWorkflows/ValidationWorkflowDropdown';
import InputComponent from '../../../components/forms/InputComponent';
import {
    commaSeparatedIdsToArray,
    commaSeparatedIdsToStringArray,
} from '../../../utils/forms';
import { useCurrentUser } from '../../../utils/usersUtils';
import { formatLabel } from '../../instances/utils';
import { useGetGroupDropdown } from '../../orgUnits/hooks/requests/useGetGroups';
import { useGetOrgUnitTypesDropdownOptions } from '../../orgUnits/orgUnitTypes/hooks/useGetOrgUnitTypesDropdownOptions';
// import {
//     NO_PERIOD,
//     periodTypeOptionsWithNoPeriod,
// } from '../../periods/constants';
import { useGetProjectsDropdownOptions } from '../../projects/hooks/requests';
import { userHasAccessToModule } from '../../users/utils';
import { CR_MODE_NONE, changeRequestModeOptions } from '../constants';
import MESSAGES from '../messages';
import { FormDataType } from '../types/forms';
import { FormLegendInput } from './FormLegendInput';
import { FormSectionCard } from './FormSectionCard';

// const useStyles = makeStyles(() => ({
//     radio: {
//         flexDirection: 'row',
//     },
// }));

// const formatBooleanForRadio = (value: boolean) => (value ? 'true' : 'false');

// const PERIOD_FIELDS = [
//     'period_type',
//     'periods_before_allowed',
//     'periods_after_allowed',
//     'single_per_period',
//     'promptness_grace_period_days',
// ] as const;

type FormFormProps = {
    currentForm: FormDataType;
    setFieldValue: (key: string, value: any) => void;
    // originalSinglePerPeriod?: boolean;
};

const FormForm: FunctionComponent<FormFormProps> = ({
    currentForm,
    setFieldValue,
    // originalSinglePerPeriod,
}) => {
    // const classes = useStyles();
    const { formatMessage } = useSafeIntl();
    // const [isEditingPeriod, setIsEditingPeriod] = useState(false);
    const { data: allProjects, isFetching: isFetchingProjects } =
        useGetProjectsDropdownOptions();
    const currentUser = useCurrentUser();
    const hasDhis2Module = userHasAccessToModule('DHIS2_MAPPING', currentUser);
    // const displayPeriods =
    //     Boolean(currentForm.period_type.value) &&
    //     currentForm.period_type.value !== NO_PERIOD;
    // Keep the period fields open when the backend returned errors on them
    // const hasPeriodErrors = PERIOD_FIELDS.some(
    //     key => (currentForm[key]?.errors?.length ?? 0) > 0,
    // );
    // const showPeriodFields = isEditingPeriod || hasPeriodErrors;

    // const setPeriodType = (value: string | null) => {
    //     let periodTypeValue = value;
    //     if (value === null || value === NO_PERIOD) {
    //         periodTypeValue = null;
    //         setFieldValue('single_per_period', false);
    //         setFieldValue('periods_before_allowed', 0);
    //         setFieldValue('periods_after_allowed', 0);
    //         setFieldValue('promptness_grace_period_days', null);
    //     } else {
    //         setFieldValue('single_per_period', originalSinglePerPeriod);
    //         setFieldValue('periods_before_allowed', 3);
    //         setFieldValue('periods_after_allowed', 3);
    //     }
    //     setFieldValue('period_type', periodTypeValue);
    // };

    // const periodTypeLabel = useMemo(() => {
    //     const option = periodTypeOptionsWithNoPeriod.find(
    //         periodOption =>
    //             periodOption.value ===
    //             (currentForm.period_type.value || NO_PERIOD),
    //     );
    //     return option ? formatMessage(option.label) : '';
    // }, [currentForm.period_type.value, formatMessage]);

    const labelKeysOptions = useMemo(() => {
        return currentForm.possible_fields.value
            .map(field => ({
                label: `${formatLabel(field)} [${field.name}]`,
                value: field.name,
            }))
            .sort((option1, option2) =>
                option1.label.localeCompare(option2.label),
            );
    }, [currentForm.possible_fields.value]);
    let orgUnitTypes;
    if (currentForm.org_unit_type_ids.value.length > 0) {
        orgUnitTypes = currentForm.org_unit_type_ids.value.join(',');
    }
    let orgUnitGroups;
    if (currentForm.org_unit_group_ids.value.length > 0) {
        orgUnitGroups = currentForm.org_unit_group_ids.value.join(',');
    }
    let projects: number[] = [];
    if (currentForm.project_ids.value.length > 0) {
        projects = currentForm.project_ids.value;
    }

    const { validation_workflow } = currentForm;
    const { data: allOrgUnitTypes, isFetching: isOuTypeLoading } =
        useGetOrgUnitTypesDropdownOptions({
            projectIds: currentForm.project_ids.value,
            // we only want to fetch the org unit types if the project ids are set, project ids is a required field
            enabled:
                currentForm.project_ids.value &&
                currentForm.project_ids.value.length > 0,
        });
    const { data: allOrgUnitGroups, isFetching: isOuGroupLoading } =
        useGetGroupDropdown(
            { projectIds: currentForm.project_ids.value.join(',') },
            // we only want to fetch the groups if the project ids are set, project ids is a required field
            Boolean(currentForm.project_ids?.value?.length),
        );

    return (
        <>
            <FormSectionCard title={formatMessage(MESSAGES.generalInformation)}>
                <Grid container spacing={2} alignItems="center">
                    <Grid xs={12} md={6} item>
                        <InputComponent
                            keyValue="name"
                            onChange={(key, value) => setFieldValue(key, value)}
                            value={currentForm.name.value}
                            errors={currentForm.name.errors}
                            type="text"
                            label={MESSAGES.name}
                            required
                        />
                    </Grid>
                    {/* <Grid xs={12} md={6} item>
                        {showPeriodFields ? (
                            <InputComponent
                                keyValue="period_type"
                                clearable
                                onChange={(key, value) => setPeriodType(value)}
                                value={
                                    currentForm.period_type.value || NO_PERIOD
                                }
                                errors={currentForm.period_type.errors}
                                type="select"
                                options={periodTypeOptionsWithNoPeriod}
                                label={MESSAGES.periodType}
                            />
                        ) : (
                            <Box mt={1}>
                                <Typography
                                    variant="caption"
                                    color="text.secondary"
                                    component="div"
                                >
                                    {formatMessage(MESSAGES.periodType)}
                                </Typography>
                                <Box
                                    display="flex"
                                    alignItems="baseline"
                                    gap={1.5}
                                >
                                    <Typography
                                        variant="body2"
                                        data-testid="period-type-label"
                                    >
                                        {periodTypeLabel}
                                    </Typography>
                                    <Link
                                        component="button"
                                        type="button"
                                        variant="body2"
                                        underline="hover"
                                        onClick={() => setIsEditingPeriod(true)}
                                    >
                                        {formatMessage(MESSAGES.changePeriod)}
                                    </Link>
                                </Box>
                            </Box>
                        )}
                    </Grid> */}
                    {/* {showPeriodFields && displayPeriods && (
                        <>
                            <Grid item xs={12} md={6}>
                                <InputWithInfos
                                    infos={formatMessage(
                                        MESSAGES.promptnessGracePeriodDaysInfo,
                                    )}
                                >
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
                                        value={
                                            currentForm
                                                .promptness_grace_period_days
                                                ?.value ?? undefined
                                        }
                                        errors={
                                            currentForm
                                                .promptness_grace_period_days
                                                ?.errors ?? []
                                        }
                                        type="number"
                                        label={
                                            MESSAGES.promptnessGracePeriodDays
                                        }
                                    />
                                </InputWithInfos>
                            </Grid>
                            <Grid item xs={12} md={6}>
                                <InputComponent
                                    className={classes.radio}
                                    dataTestId="single_per_period"
                                    keyValue="single_per_period"
                                    required
                                    onChange={(key, value) => {
                                        setFieldValue(key, value === 'true');
                                    }}
                                    value={formatBooleanForRadio(
                                        currentForm.single_per_period.value ??
                                            false,
                                    )}
                                    errors={
                                        currentForm.single_per_period.value ===
                                        null
                                            ? [
                                                  formatMessage(
                                                      MESSAGES.singlePerPeriodSelect,
                                                  ),
                                              ]
                                            : []
                                    }
                                    type="radio"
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
                                    clearable={false}
                                    label={MESSAGES.singlePerPeriod}
                                    withMarginTop={false}
                                />
                            </Grid>
                            <Grid item xs={12} md={6}>
                                <InputComponent
                                    keyValue="periods_before_allowed"
                                    onChange={(key, value) =>
                                        setFieldValue(key, value)
                                    }
                                    value={
                                        currentForm.periods_before_allowed.value
                                    }
                                    errors={
                                        currentForm.periods_before_allowed
                                            .errors
                                    }
                                    type="number"
                                    label={MESSAGES.periodsBeforeAllowed}
                                    required
                                />
                            </Grid>
                            <Grid item xs={12} md={6}>
                                <InputComponent
                                    keyValue="periods_after_allowed"
                                    onChange={(key, value) =>
                                        setFieldValue(key, value)
                                    }
                                    value={
                                        currentForm.periods_after_allowed.value
                                    }
                                    errors={
                                        currentForm.periods_after_allowed.errors
                                    }
                                    type="number"
                                    label={MESSAGES.periodsAfterAllowed}
                                    required
                                />
                            </Grid>
                        </>
                    )} */}
                </Grid>
            </FormSectionCard>

            <FormSectionCard
                title={formatMessage(MESSAGES.projectsAndOrgUnits)}
                subtitle={formatMessage(MESSAGES.projectsAndOrgUnitsInfo)}
            >
                <InputComponent
                    multi
                    clearable
                    keyValue="project_ids"
                    onChange={(key, value) =>
                        setFieldValue(key, commaSeparatedIdsToArray(value))
                    }
                    value={projects.join(',')}
                    errors={currentForm.project_ids.errors}
                    type="select"
                    options={allProjects || []}
                    label={MESSAGES.projects}
                    required
                    loading={isFetchingProjects}
                />
                <Grid container spacing={2}>
                    <Grid item xs={12} md={6}>
                        <InputWithInfos
                            infos={formatMessage(MESSAGES.projectsInfo)}
                        >
                            <InputComponent
                                multi
                                clearable
                                keyValue="org_unit_type_ids"
                                onChange={(key, value) =>
                                    setFieldValue(
                                        key,
                                        commaSeparatedIdsToArray(value),
                                    )
                                }
                                value={orgUnitTypes}
                                errors={currentForm.org_unit_type_ids.errors}
                                type="select"
                                options={allOrgUnitTypes || []}
                                label={MESSAGES.orgUnitsTypes}
                                loading={isOuTypeLoading}
                                disabled={
                                    !currentForm.project_ids.value ||
                                    currentForm.project_ids.value.length === 0
                                }
                            />
                        </InputWithInfos>
                    </Grid>
                    <Grid item xs={12} md={6}>
                        <InputWithInfos
                            infos={formatMessage(MESSAGES.orgUnitGroupsInfo)}
                        >
                            <InputComponent
                                multi
                                clearable
                                keyValue="org_unit_group_ids"
                                onChange={(key, value) =>
                                    setFieldValue(
                                        key,
                                        commaSeparatedIdsToArray(value),
                                    )
                                }
                                value={orgUnitGroups}
                                errors={currentForm.org_unit_group_ids.errors}
                                type="select"
                                options={allOrgUnitGroups || []}
                                label={MESSAGES.orgUnitsGroups}
                                loading={isOuGroupLoading}
                                disabled={
                                    !currentForm.project_ids?.value?.length
                                }
                            />
                        </InputWithInfos>
                    </Grid>
                </Grid>
                <Box mt={2}>
                    <FormLegendInput
                        currentForm={currentForm}
                        setFieldValue={setFieldValue}
                    />
                </Box>
            </FormSectionCard>

            <FormSectionCard
                title={formatMessage(MESSAGES.advancedSettings)}
                subtitle={formatMessage(MESSAGES.advancedSettingsInfo)}
                collapsible
            >
                <Grid container spacing={2}>
                    <Grid item xs={12} md={6}>
                        <InputComponent
                            keyValue="device_field"
                            onChange={(key, value) => setFieldValue(key, value)}
                            value={currentForm.device_field.value}
                            errors={currentForm.device_field.errors}
                            type="text"
                            label={MESSAGES.deviceField}
                        />
                    </Grid>
                    <Grid item xs={12} md={6}>
                        <InputComponent
                            keyValue="location_field"
                            onChange={(key, value) => setFieldValue(key, value)}
                            value={currentForm.location_field.value}
                            errors={currentForm.location_field.errors}
                            type="text"
                            label={MESSAGES.locationField}
                        />
                    </Grid>
                </Grid>
                <InputComponent
                    multi
                    clearable
                    keyValue="label_keys"
                    onChange={(key, value) => {
                        setFieldValue(
                            key,
                            commaSeparatedIdsToStringArray(value),
                        );
                    }}
                    value={currentForm.label_keys.value}
                    errors={currentForm.possible_fields.errors}
                    type="select"
                    options={labelKeysOptions}
                    label={MESSAGES.fields}
                />
                <InputComponent
                    multi
                    clearable
                    keyValue="summary_fields"
                    onChange={(key, value) => {
                        setFieldValue(
                            key,
                            commaSeparatedIdsToStringArray(value),
                        );
                    }}
                    value={currentForm.summary_fields.value}
                    errors={currentForm.summary_fields.errors}
                    type="select"
                    options={labelKeysOptions}
                    label={MESSAGES.summaryFields}
                    helperText={formatMessage(MESSAGES.summaryFieldsHelp)}
                />
                <InputComponent
                    keyValue="non_pii_fields_enabled"
                    onChange={(_key, value) =>
                        setFieldValue('non_pii_fields', value ? [] : null)
                    }
                    value={currentForm.non_pii_fields.value !== null}
                    type="checkbox"
                    label={MESSAGES.restrictPii}
                />
                {currentForm.non_pii_fields.value !== null && (
                    <InputComponent
                        multi
                        clearable
                        keyValue="non_pii_fields"
                        onChange={(key, value) => {
                            setFieldValue(
                                key,
                                commaSeparatedIdsToStringArray(value),
                            );
                        }}
                        value={currentForm.non_pii_fields.value}
                        errors={currentForm.non_pii_fields.errors}
                        type="select"
                        options={labelKeysOptions}
                        label={MESSAGES.nonPiiFields}
                        helperText={formatMessage(MESSAGES.nonPiiFieldsHelp)}
                    />
                )}
                <Grid container spacing={2} alignItems="center">
                    <Grid item xs={12} md={6}>
                        <InputComponent
                            keyValue="change_request_mode"
                            clearable
                            onChange={(key, value) => setFieldValue(key, value)}
                            value={
                                currentForm.change_request_mode.value ||
                                CR_MODE_NONE
                            }
                            errors={currentForm.change_request_mode.errors}
                            type="select"
                            options={changeRequestModeOptions}
                            label={MESSAGES.changeRequestMode}
                        />
                    </Grid>
                    {hasDhis2Module && (
                        <Grid item xs={12} md={6}>
                            <InputComponent
                                keyValue="derived"
                                onChange={(key, value) =>
                                    setFieldValue(key, value)
                                }
                                value={currentForm.derived.value}
                                errors={currentForm.derived.errors}
                                type="checkbox"
                                required
                                label={MESSAGES.derived}
                            />
                        </Grid>
                    )}
                </Grid>
                <ValidationWorkflowDropdown
                    clearable
                    keyValue="validation_workflow"
                    onChange={(key, value) => setFieldValue(key, value)}
                    value={validation_workflow?.value}
                    errors={currentForm?.validation_workflow?.errors ?? []}
                    disabled={!Boolean(validation_workflow)}
                    label={MESSAGES.validationWorkflow}
                />
            </FormSectionCard>
        </>
    );
};

export default FormForm;

import React, { FunctionComponent, useMemo } from 'react';
import Box from '@mui/material/Box/Box';
import Divider from '@mui/material/Divider/Divider';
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
import { FormValues } from '../types/forms';
import { FormLegendInput } from './FormLegendInput';
import { FormPeriodTypeField } from './FormPeriodTypeField';
import { FormSectionCard, FormSubsection } from './FormSectionCard';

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
    values: FormValues;
    // Sets the value and marks the field as touched
    setFieldValue: (key: string, value: any) => void;
    // Translated validation errors of a field, from useTranslatedErrors
    getErrors: (key: string) => string[];
    // originalSinglePerPeriod?: boolean;
};

const FormForm: FunctionComponent<FormFormProps> = ({
    values,
    setFieldValue,
    getErrors,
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
    //     Boolean(values.period_type) &&
    //     values.period_type !== NO_PERIOD;
    // Keep the period fields open when the backend returned errors on them
    // const hasPeriodErrors = PERIOD_FIELDS.some(
    //     key => getErrors(key).length > 0,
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
    //             (values.period_type || NO_PERIOD),
    //     );
    //     return option ? formatMessage(option.label) : '';
    // }, [values.period_type, formatMessage]);

    const labelKeysOptions = useMemo(() => {
        return values.possible_fields
            .map(field => ({
                label: `${formatLabel(field)} [${field.name}]`,
                value: field.name,
            }))
            .sort((option1, option2) =>
                option1.label.localeCompare(option2.label),
            );
    }, [values.possible_fields]);
    let orgUnitTypes;
    if (values.org_unit_type_ids.length > 0) {
        orgUnitTypes = values.org_unit_type_ids.join(',');
    }
    let orgUnitGroups;
    if (values.org_unit_group_ids.length > 0) {
        orgUnitGroups = values.org_unit_group_ids.join(',');
    }
    let projects: number[] = [];
    if (values.project_ids.length > 0) {
        projects = values.project_ids;
    }

    const { data: allOrgUnitTypes, isFetching: isOuTypeLoading } =
        useGetOrgUnitTypesDropdownOptions({
            projectIds: values.project_ids,
            // we only want to fetch the org unit types if the project ids are set, project ids is a required field
            enabled: values.project_ids && values.project_ids.length > 0,
        });
    const { data: allOrgUnitGroups, isFetching: isOuGroupLoading } =
        useGetGroupDropdown(
            { projectIds: values.project_ids.join(',') },
            // we only want to fetch the groups if the project ids are set, project ids is a required field
            Boolean(values.project_ids?.length),
        );

    return (
        <>
            <FormSectionCard title={formatMessage(MESSAGES.generalInformation)}>
                <Grid container spacing={2} alignItems="flex-start">
                    <Grid xs={12} md={6} item>
                        <InputComponent
                            keyValue="name"
                            onChange={(key, value) => setFieldValue(key, value)}
                            value={values.name}
                            errors={getErrors('name')}
                            type="text"
                            label={MESSAGES.name}
                            required
                        />
                    </Grid>
                    <Grid xs={12} md={6} item>
                        <FormPeriodTypeField periodType={values.period_type} />
                    </Grid>
                    {/* <Grid xs={12} md={6} item>
                        {showPeriodFields ? (
                            <InputComponent
                                keyValue="period_type"
                                clearable
                                onChange={(key, value) => setPeriodType(value)}
                                value={
                                    values.period_type || NO_PERIOD
                                }
                                errors={getErrors('period_type')}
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
                                            values.promptness_grace_period_days ?? undefined
                                        }
                                        errors={
                                            getErrors('promptness_grace_period_days')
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
                                        values.single_per_period ??
                                            false,
                                    )}
                                    errors={
                                        values.single_per_period ===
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
                                        values.periods_before_allowed
                                    }
                                    errors={
                                        getErrors('periods_before_allowed')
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
                                        values.periods_after_allowed
                                    }
                                    errors={
                                        getErrors('periods_after_allowed')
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
                    errors={getErrors('project_ids')}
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
                                errors={getErrors('org_unit_type_ids')}
                                type="select"
                                options={allOrgUnitTypes || []}
                                label={MESSAGES.orgUnitsTypes}
                                loading={isOuTypeLoading}
                                disabled={
                                    !values.project_ids ||
                                    values.project_ids.length === 0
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
                                errors={getErrors('org_unit_group_ids')}
                                type="select"
                                options={allOrgUnitGroups || []}
                                label={MESSAGES.orgUnitsGroups}
                                loading={isOuGroupLoading}
                                disabled={!values.project_ids?.length}
                            />
                        </InputWithInfos>
                    </Grid>
                </Grid>
                <Box mt={2}>
                    <FormLegendInput
                        values={values}
                        setFieldValue={setFieldValue}
                    />
                </Box>
            </FormSectionCard>

            <FormSectionCard
                title={formatMessage(MESSAGES.advancedSettings)}
                subtitle={formatMessage(MESSAGES.advancedSettingsInfo)}
                collapsible
            >
                <FormSubsection
                    title={formatMessage(MESSAGES.fieldsSection)}
                    subtitle={formatMessage(MESSAGES.fieldsSectionInfo)}
                >
                    <Grid container spacing={2}>
                        <Grid item xs={12} md={6}>
                            <InputComponent
                                keyValue="device_field"
                                onChange={(key, value) =>
                                    setFieldValue(key, value)
                                }
                                value={values.device_field}
                                errors={getErrors('device_field')}
                                type="text"
                                label={MESSAGES.deviceField}
                            />
                        </Grid>
                        <Grid item xs={12} md={6}>
                            <InputComponent
                                keyValue="location_field"
                                onChange={(key, value) =>
                                    setFieldValue(key, value)
                                }
                                value={values.location_field}
                                errors={getErrors('location_field')}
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
                        value={values.label_keys}
                        errors={getErrors('label_keys')}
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
                        value={values.summary_fields}
                        errors={getErrors('summary_fields')}
                        type="select"
                        options={labelKeysOptions}
                        label={MESSAGES.summaryFields}
                        helperText={formatMessage(MESSAGES.summaryFieldsHelp)}
                    />
                </FormSubsection>
                <Divider sx={{ mt: 3 }} />
                <FormSubsection
                    title={formatMessage(MESSAGES.personalDataAndWorkflow)}
                    subtitle={formatMessage(
                        MESSAGES.personalDataAndWorkflowInfo,
                    )}
                >
                    <InputComponent
                        keyValue="non_pii_fields_enabled"
                        onChange={(_key, value) =>
                            setFieldValue('non_pii_fields', value ? [] : null)
                        }
                        value={values.non_pii_fields !== null}
                        type="checkbox"
                        label={MESSAGES.restrictPii}
                    />
                    {values.non_pii_fields !== null && (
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
                            value={values.non_pii_fields}
                            errors={getErrors('non_pii_fields')}
                            type="select"
                            options={labelKeysOptions}
                            label={MESSAGES.nonPiiFields}
                            helperText={formatMessage(
                                MESSAGES.nonPiiFieldsHelp,
                            )}
                        />
                    )}
                    <Grid container spacing={2} alignItems="center">
                        <Grid item xs={12} md={6}>
                            <InputComponent
                                keyValue="change_request_mode"
                                clearable
                                onChange={(key, value) =>
                                    setFieldValue(key, value)
                                }
                                value={
                                    values.change_request_mode || CR_MODE_NONE
                                }
                                errors={getErrors('change_request_mode')}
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
                                    value={values.derived}
                                    errors={getErrors('derived')}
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
                        value={values.validation_workflow ?? undefined}
                        errors={getErrors('validation_workflow')}
                        label={MESSAGES.validationWorkflow}
                    />
                </FormSubsection>
            </FormSectionCard>
        </>
    );
};

export default FormForm;

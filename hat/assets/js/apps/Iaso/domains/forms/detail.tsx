import React, {
    FunctionComponent,
    useCallback,
    useMemo,
    useState,
} from 'react';
import Box from '@mui/material/Box/Box';
import makeStyles from '@mui/styles/makeStyles/makeStyles';
import {
    LoadingSpinner,
    useGoBack,
    useRedirectTo,
    useRedirectToReplace,
    useSafeIntl,
} from 'bluesquare-components';
import { useFormik } from 'formik';
import { FormPredefinedFilters } from 'Iaso/domains/forms/components/FormPredefinedFilters';
import { TopBarWithTabs } from '../../components/nav/TopBarWithTabs';
import { baseUrls } from '../../constants/urls';
import {
    useApiErrorValidation,
    useTranslatedErrors,
} from '../../libs/validation';
import { useParamsObject } from '../../routing/hooks/useParamsObject';
import { FormAttachments } from './components/FormAttachments';
import { FormDetailHeader } from './components/FormDetailHeader';
import FormForm from './components/FormFormComponent';
import { FormPeriodDeadline } from './components/FormPeriodDeadline';
import FormVersions from './components/FormVersionsComponent';
import { CR_MODE_NONE } from './constants';
import { useSaveForm } from './hooks/useSaveForm';
import MESSAGES from './messages';
import { useGetForm } from './requests';
import { Form, FormParams, FormValues } from './types/forms';
import { useFormDetailValidation } from './validation';

const TOP_BAR_HEIGHT = 64;
const TOP_BAR_WITH_TABS_HEIGHT = 112;
const DETAILS_MAX_WIDTH = 860;

const useStyles = makeStyles(theme => ({
    page: {
        height: `calc(100vh - ${TOP_BAR_WITH_TABS_HEIGHT}px)`,
        overflow: 'auto',
        backgroundColor: theme.palette.grey[100],
        padding: theme.spacing(0, 4, 4),
        [theme.breakpoints.down('md')]: {
            padding: theme.spacing(0, 2, 2),
        },
    },
    pageWithoutTabs: {
        height: `calc(100vh - ${TOP_BAR_HEIGHT}px)`,
    },
}));

type Tab =
    | 'details'
    | 'period_deadline'
    | 'versions'
    | 'attachments'
    | 'filters';

const TAB_TITLES: Record<Tab, (typeof MESSAGES)[keyof typeof MESSAGES]> = {
    details: MESSAGES.details,
    period_deadline: MESSAGES.periodSubmissionDeadline,
    versions: MESSAGES.formVersions,
    attachments: MESSAGES.attachments,
    filters: MESSAGES.predefinedFilters,
};

const defaultForm = {
    id: null,
    name: '',
    short_name: '',
    depth: null,
    org_unit_type_ids: [],
    org_unit_group_ids: [],
    project_ids: [],
    period_type: null,
    derived: false,
    single_per_period: false,
    periods_before_allowed: 0,
    periods_after_allowed: 0,
    promptness_grace_period_days: null,
    device_field: 'deviceid',
    location_field: '',
    possible_fields: [],
    label_keys: [],
    non_pii_fields: null,
    summary_fields: [],
    legend_threshold: null,
    change_request_mode: CR_MODE_NONE,
    validation_workflow: null,
};

const formatFormData = (value?: Record<string, any> | null): FormValues => {
    let form = value;
    if (!form) form = defaultForm;
    return {
        id: form.id,
        name: form.name,
        short_name: form.short_name,
        depth: form.depth,
        org_unit_type_ids: form.org_unit_types
            ? form.org_unit_types.map((ot: any) => ot.id)
            : [],
        org_unit_group_ids: form.org_unit_groups
            ? form.org_unit_groups.map((g: any) => g.id)
            : [],
        project_ids: form.projects ? form.projects.map((p: any) => p.id) : [],
        period_type:
            form.period_type && form.period_type !== ''
                ? form.period_type
                : undefined,
        derived: form.derived,
        single_per_period: form.single_per_period,
        periods_before_allowed: form.periods_before_allowed,
        periods_after_allowed: form.periods_after_allowed,
        promptness_grace_period_days: form.promptness_grace_period_days ?? null,
        track_promptness: form.promptness_grace_period_days != null,
        device_field: form.device_field,
        location_field: form.location_field,
        possible_fields: form.possible_fields ?? defaultForm.possible_fields,
        label_keys: form.label_keys ?? defaultForm.label_keys,
        non_pii_fields: form.non_pii_fields ?? defaultForm.non_pii_fields,
        summary_fields: form.summary_fields ?? defaultForm.summary_fields,
        legend_threshold: form.legend_threshold,
        change_request_mode: form.change_request_mode,
        validation_workflow: form.validation_workflow,
    } as FormValues;
};

const FormDetail: FunctionComponent = () => {
    const params = useParamsObject(
        baseUrls.formDetail,
    ) as unknown as FormParams;
    const goBack = useGoBack(baseUrls.forms);
    const { data: form, isLoading: isFormLoading } = useGetForm(
        params.formId,
        Boolean(params.formId) && params.formId !== '0',
        [
            'id',
            'name',
            'org_unit_types',
            'org_unit_groups',
            'projects',
            'period_type',
            'derived',
            'single_per_period',
            'periods_before_allowed',
            'periods_after_allowed',
            'promptness_grace_period_days',
            'device_field',
            'location_field',
            'label_keys',
            'non_pii_fields',
            'summary_fields',
            'possible_fields',
            'legend_threshold',
            'change_request_mode',
            'validation_workflow',
        ].join(','),
    );
    const [tab, setTab] = useState<Tab>((params.tab as Tab) || 'details');
    const redirectToReplace = useRedirectToReplace();
    const redirectTo = useRedirectTo();
    const { formatMessage } = useSafeIntl();
    const classes: Record<string, string> = useStyles();
    const isNew = params.formId === '0';

    const { mutateAsync: saveForm } = useSaveForm();
    const { apiErrors, payload, mutation } = useApiErrorValidation<
        FormValues,
        Form
    >({
        mutationFn: saveForm,
    });
    const validationSchema = useFormDetailValidation(apiErrors, payload);
    const initialValues = useMemo(() => formatFormData(form), [form]);
    const {
        values,
        errors,
        touched,
        dirty,
        isValid,
        isSubmitting,
        setFieldValue,
        setFieldTouched,
        handleSubmit,
        resetForm,
        initialValues: savedValues,
    } = useFormik<FormValues>({
        initialValues,
        enableReinitialize: true,
        validationSchema,
        onSubmit: async (submittedValues, helpers) => {
            const savedForm = await mutation(submittedValues, helpers);
            if (!savedForm) return;
            if (isNew) {
                redirectToReplace(baseUrls.formDetail, {
                    formId: String(savedForm.id),
                });
            } else {
                helpers.resetForm({ values: submittedValues });
            }
        },
    });

    const onChange = useCallback(
        (keyValue: string, value: any) => {
            setFieldTouched(keyValue, true, false);
            setFieldValue(keyValue, value);
        },
        [setFieldTouched, setFieldValue],
    );
    const getErrors = useTranslatedErrors({
        errors,
        touched,
        formatMessage,
        messages: MESSAGES,
    });

    const handleCancel = useCallback(
        () => (isNew ? goBack() : resetForm()),
        [goBack, resetForm, isNew],
    );

    const handleChangeTab = (newTab: Tab) => {
        setTab(newTab);
        const newParams = {
            ...params,
            tab: newTab,
        };
        redirectToReplace(baseUrls.formDetail, newParams);
    };

    const topBarTabs = useMemo(
        () =>
            isNew
                ? []
                : [
                      {
                          value: 'details' as const,
                          label: formatMessage(MESSAGES.details),
                      },
                      {
                          value: 'period_deadline' as const,
                          label: formatMessage(MESSAGES.periodDeadlineTab),
                      },
                      {
                          value: 'versions' as const,
                          label: formatMessage(MESSAGES.formVersions),
                      },
                  ],
        [formatMessage, isNew],
    );
    const formId = parseInt(params.formId, 10);
    return (
        <>
            <TopBarWithTabs<Tab>
                title={`${formatMessage(MESSAGES.detailTitle)}: ${values.name}`}
                tabs={topBarTabs}
                tab={tab}
                handleChangeTab={handleChangeTab}
                displayBackButton
                goBack={() => redirectTo(baseUrls.forms)}
            />
            {(isFormLoading || isSubmitting) && <LoadingSpinner />}
            <Box
                className={`${classes.page} ${
                    isNew ? classes.pageWithoutTabs : ''
                }`}
            >
                <FormDetailHeader
                    title={formatMessage(TAB_TITLES[tab])}
                    formId={isNew ? undefined : formId}
                    isModified={dirty}
                    showCancel
                    cancelDisabled={!isNew && !dirty}
                    saveDisabled={!dirty || !isValid || isSubmitting}
                    onCancel={handleCancel}
                    onSave={() => handleSubmit()}
                    maxWidth={DETAILS_MAX_WIDTH}
                />
                <Box maxWidth={DETAILS_MAX_WIDTH} mx="auto">
                    {tab === 'details' && (
                        <FormForm
                            values={values}
                            setFieldValue={onChange}
                            getErrors={getErrors}
                            onEditPeriodType={
                                isNew
                                    ? undefined
                                    : () => handleChangeTab('period_deadline')
                            }
                        />
                    )}
                    {!isNew && (
                        <>
                            {tab === 'period_deadline' && (
                                <FormPeriodDeadline
                                    values={values}
                                    setFieldValue={onChange}
                                    getErrors={getErrors}
                                    originalSinglePerPeriod={Boolean(
                                        initialValues.single_per_period,
                                    )}
                                    formId={formId}
                                    savedPromptnessPeriodType={
                                        savedValues.track_promptness
                                            ? savedValues.period_type
                                            : undefined
                                    }
                                />
                            )}
                            {tab === 'versions' && (
                                <FormVersions
                                    periodType={values.period_type || undefined}
                                    formId={formId}
                                    params={params}
                                />
                            )}
                            {tab === 'attachments' && (
                                <FormAttachments params={params} />
                            )}
                            {tab === 'filters' && (
                                <FormPredefinedFilters params={params} />
                            )}
                        </>
                    )}
                </Box>
            </Box>
        </>
    );
};

export default FormDetail;

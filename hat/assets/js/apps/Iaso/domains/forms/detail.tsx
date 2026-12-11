import React, {
    FunctionComponent,
    useCallback,
    useEffect,
    useMemo,
    useState,
} from 'react';
import Box from '@mui/material/Box/Box';
import makeStyles from '@mui/styles/makeStyles/makeStyles';
import {
    LoadingSpinner,
    useGoBack,
    useRedirectToReplace,
    useSafeIntl,
} from 'bluesquare-components';
import isEqual from 'lodash/isEqual';
import mapValues from 'lodash/mapValues';
import { useQueryClient } from 'react-query';
import { FormPredefinedFilters } from 'Iaso/domains/forms/components/FormPredefinedFilters';
import { isApiError400 } from 'Iaso/libs/Api';
import { TopBarWithTabs } from '../../components/nav/TopBarWithTabs';
import { openSnackBar } from '../../components/snackBars/EventDispatcher';
import { succesfullSnackBar } from '../../constants/snackBars';
import { baseUrls } from '../../constants/urls';
import { useFormState } from '../../hooks/form';
import { useParamsObject } from '../../routing/hooks/useParamsObject';
import { isFieldValid, isFormValid } from '../../utils/forms';
import { NO_PERIOD } from '../periods/constants';
import { FormAttachments } from './components/FormAttachments';
import { FormDetailHeader } from './components/FormDetailHeader';
import FormForm from './components/FormFormComponent';
import FormVersions from './components/FormVersionsComponent';
import { requiredFields } from './config/index';
import { CR_MODE_NONE } from './constants';
import MESSAGES from './messages';
import { createForm, updateForm, useGetForm } from './requests';
import { FormDataType, FormParams, FormWritePayload } from './types/forms';

// Heights of the top bar, with and without its tabs row
const TOP_BAR_HEIGHT = 64;
const TOP_BAR_WITH_TABS_HEIGHT = 112;
const DETAILS_MAX_WIDTH = 860;

const useStyles = makeStyles(theme => ({
    // The page scrolls inside this box so that the header can stick to its top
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
    | 'period-deadline'
    | 'versions'
    | 'attachments'
    | 'filters';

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

// Detail API payload is wider than `Form` (short_name, nested relations, etc.).
const formatFormData = (value?: Record<string, any> | null) => {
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
        device_field: form.device_field,
        location_field: form.location_field,
        possible_fields: form.possible_fields ?? defaultForm.possible_fields,
        label_keys: form.label_keys ?? defaultForm.label_keys,
        non_pii_fields: form.non_pii_fields ?? defaultForm.non_pii_fields,
        summary_fields: form.summary_fields ?? defaultForm.summary_fields,
        legend_threshold: form.legend_threshold,
        change_request_mode: form.change_request_mode,
        validation_workflow: form.validation_workflow,
    };
};

const getFormWritePayload = (formState: FormDataType): FormWritePayload => ({
    id: formState.id.value,
    name: formState.name.value,
    short_name: formState.short_name.value,
    depth: formState.depth.value,
    org_unit_type_ids: formState.org_unit_type_ids.value,
    org_unit_group_ids: formState.org_unit_group_ids.value,
    project_ids: formState.project_ids.value,
    period_type: formState.period_type.value,
    derived: formState.derived.value,
    single_per_period: formState.single_per_period.value,
    periods_before_allowed: formState.periods_before_allowed.value,
    periods_after_allowed: formState.periods_after_allowed.value,
    device_field: formState.device_field.value,
    location_field: formState.location_field.value,
    label_keys: formState.label_keys.value,
    non_pii_fields: formState.non_pii_fields.value,
    summary_fields: formState.summary_fields.value,
    legend_threshold: formState.legend_threshold?.value,
    change_request_mode: formState.change_request_mode.value,
    validation_workflow: formState.validation_workflow?.value,
    ...(formState.period_type.value
        ? {
              promptness_grace_period_days:
                  formState.promptness_grace_period_days?.value,
          }
        : {}),
});

const FormDetail: FunctionComponent = () => {
    const params = useParamsObject(
        baseUrls.formDetail,
    ) as unknown as FormParams;
    const goBack = useGoBack(baseUrls.forms);
    const queryClient = useQueryClient();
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
    const [isLoading, setIsLoading] = useState(false);
    const [isSaved, setIsSaved] = useState(false);
    const [tab, setTab] = useState<Tab>((params.tab as Tab) || 'details');
    const redirectToReplace = useRedirectToReplace();
    const { formatMessage } = useSafeIntl();
    const classes: Record<string, string> = useStyles();
    const [currentForm, setFieldValue, setFieldErrors, setFormState] =
        useFormState(formatFormData(form));
    const isFormModified = useMemo(() => {
        return (
            !isEqual(
                mapValues(currentForm, v => v.value),
                formatFormData(form),
            ) && !isSaved
        );
    }, [currentForm, form, isSaved]);

    const detailRequiredFields = useMemo(() => {
        if (
            currentForm.period_type.value === NO_PERIOD ||
            !currentForm.period_type.value
        ) {
            return requiredFields.filter(
                field => field.key !== 'single_per_period',
            );
        }
        return requiredFields;
    }, [currentForm.period_type.value]);
    const isNew = params.formId === '0';
    const onConfirm = async () => {
        const formData = getFormWritePayload(currentForm);
        let isUpdate = false;
        let saveForm;

        if (isNew) {
            saveForm = createForm(formData);
        } else {
            const formId: number | null = currentForm.id.value;
            if (formId === null) {
                return;
            }
            isUpdate = true;
            saveForm = updateForm(formId, formData);
        }
        setIsLoading(true);
        let savedFormData;
        try {
            savedFormData = await saveForm;
            queryClient.invalidateQueries(['forms']);
            openSnackBar(succesfullSnackBar());

            if (!isUpdate) {
                redirectToReplace(baseUrls.formDetail, {
                    formId: String(savedFormData.id),
                });
            }
        } catch (error: unknown) {
            if (!isApiError400(error)) {
                return;
            }
            Object.entries(error.details).forEach(
                ([errorKey, errorMessages]) => {
                    setFieldErrors(errorKey, errorMessages);
                },
            );
        } finally {
            setIsLoading(false);
            setIsSaved(true);
        }
    };

    const handleReset = useCallback(() => {
        setFormState(formatFormData(form));
    }, [form, setFormState]);

    const onChange = useCallback(
        (keyValue: string, value: any) => {
            if (isSaved) setIsSaved(false);
            setFieldValue(keyValue, value);
            if (!isFieldValid(keyValue, value, detailRequiredFields)) {
                setFieldErrors(keyValue, [
                    formatMessage(MESSAGES.requiredField),
                ]);
            }
        },
        [
            isSaved,
            setFieldValue,
            detailRequiredFields,
            setFieldErrors,
            formatMessage,
        ],
    );

    const handleCancel = useCallback(
        () => (isNew ? goBack() : handleReset()),
        [goBack, handleReset, isNew],
    );

    const handleChangeTab = (newTab: Tab) => {
        setTab(newTab);
        const newParams = {
            ...params,
            tab: newTab,
        };
        redirectToReplace(baseUrls.formDetail, newParams);
    };
    useEffect(() => {
        if (form) {
            setFormState(formatFormData(form));
        }
    }, [form, setFormState]);

    // const originalSinglePerPeriod = useMemo(() => {
    //     let singlePerPeriodValue = false;
    //     if (form) {
    //         singlePerPeriodValue = form.period_type
    //             ? form.single_per_period
    //             : false;
    //     }
    //     return singlePerPeriodValue;
    // }, [form]);
    const topBarTabs = useMemo(
        () =>
            isNew
                ? []
                : [
                      {
                          value: 'details' as const,
                          label: formatMessage(MESSAGES.details),
                      },
                      //   {
                      //       value: 'period-deadline' as const,
                      //       label: formatMessage(MESSAGES.periodDeadlineTab),
                      //   },
                      //   {
                      //       value: 'versions' as const,
                      //       label: formatMessage(MESSAGES.formVersions),
                      //   },
                      //   {
                      //       value: 'attachments' as const,
                      //       label: formatMessage(MESSAGES.attachments),
                      //   },
                      //   {
                      //       value: 'filters' as const,
                      //       label: formatMessage(MESSAGES.predefinedFilters),
                      //   },
                  ],
        [formatMessage, isNew],
    );
    const formId = parseInt(params.formId, 10);
    return (
        <>
            <TopBarWithTabs<Tab>
                title={`${formatMessage(MESSAGES.detailTitle)}: ${
                    currentForm.name.value
                }`}
                tabs={topBarTabs}
                tab={tab}
                handleChangeTab={handleChangeTab}
                displayBackButton
                goBack={() => goBack()}
            />
            {(isLoading || isFormLoading) && <LoadingSpinner />}
            <Box
                className={`${classes.page} ${
                    isNew ? classes.pageWithoutTabs : ''
                }`}
            >
                <FormDetailHeader
                    title={formatMessage(MESSAGES.details)}
                    formId={isNew ? undefined : formId}
                    periodType={currentForm.period_type.value}
                    isModified={isFormModified}
                    showCancel={currentForm.id.value !== ''}
                    cancelDisabled={!isNew && !isFormModified}
                    saveDisabled={
                        !isFormModified ||
                        !isFormValid(detailRequiredFields, currentForm)
                    }
                    onCancel={handleCancel}
                    onSave={() => onConfirm()}
                    maxWidth={DETAILS_MAX_WIDTH}
                />
                <Box maxWidth={DETAILS_MAX_WIDTH} mx="auto">
                    {tab === 'details' && (
                        <FormForm
                            currentForm={currentForm}
                            setFieldValue={onChange}
                            // originalSinglePerPeriod={originalSinglePerPeriod}
                        />
                    )}
                    {!isNew && (
                        <>
                            {tab === 'versions' && (
                                <FormVersions
                                    periodType={
                                        currentForm.period_type.value ||
                                        undefined
                                    }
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

import React, {
    FunctionComponent,
    SyntheticEvent,
    useCallback,
    useEffect,
    useMemo,
    useState,
} from 'react';
import AttachFileIcon from '@mui/icons-material/AttachFile';
import EventNoteOutlinedIcon from '@mui/icons-material/EventNoteOutlined';
import FilterListIcon from '@mui/icons-material/FilterList';
import LayersOutlinedIcon from '@mui/icons-material/LayersOutlined';
import TuneIcon from '@mui/icons-material/Tune';
import Tab from '@mui/material/Tab/Tab';
import Tabs from '@mui/material/Tabs/Tabs';
import {
    IntlMessage,
    LoadingSpinner,
    useGoBack,
    useRedirectTo,
    useRedirectToReplace,
    useSafeIntl,
} from 'bluesquare-components';
import { useFormik } from 'formik';
import {
    GREY_PAGE_BODY_PADDING_Y,
    GreyPageWrapper,
} from 'Iaso/components/GreyPageWrapper';
import { FormPredefinedFilters } from 'Iaso/domains/forms/components/FormPredefinedFilters';
import { smallTabsOverrides } from 'Iaso/styles';
import { SxStyles } from 'Iaso/types/general';
import TopBar from '../../components/nav/TopBarComponent';
import { baseUrls } from '../../constants/urls';
import {
    useApiErrorValidation,
    useTranslatedErrors,
} from '../../libs/validation';
import { useParamsObject } from '../../routing/hooks/useParamsObject';
import { FormAttachments } from './components/FormAttachments';
import {
    FormDetailHeaderActions,
    FormDetailHeaderTitle,
} from './components/FormDetailHeader';
import FormForm from './components/FormFormComponent';
import { FormSubmissionDeadline } from './components/FormSubmissionDeadline';
import FormVersions from './components/FormVersionsComponent';
import { CR_MODE_NONE } from './constants';
import { useSaveForm } from './hooks/useSaveForm';
import MESSAGES from './messages';
import { useGetForm } from './requests';
import { Form, FormParams, FormValues } from './types/forms';
import { hasPeriod } from './utils';
import { useFormDetailValidation } from './validation';

const styles = {
    tabs: {
        ...smallTabsOverrides,
        flexShrink: 0,
        marginBottom: 3,
        position: 'sticky',
        // Sticky offsets start below the scroll container's padding.
        top: theme => theme.spacing(-GREY_PAGE_BODY_PADDING_Y),
        zIndex: 2,
        // Opaque so the scrolled content doesn't show through.
        backgroundColor: theme => theme.palette.primary.background,
    },
} satisfies SxStyles;

type Tab =
    | 'details'
    | 'versions'
    | 'submission_deadline'
    | 'attachments'
    | 'filters';

type TabConfig = {
    value: Tab;
    label: IntlMessage;
    Icon: typeof TuneIcon;
    needsSavedForm?: boolean;
    needsPeriod?: boolean;
};

const DEFAULT_TAB: Tab = 'details';

const TABS: TabConfig[] = [
    { value: 'details', label: MESSAGES.details, Icon: TuneIcon },
    {
        value: 'versions',
        label: MESSAGES.versions,
        Icon: LayersOutlinedIcon,
        needsSavedForm: true,
    },
    {
        value: 'submission_deadline',
        label: MESSAGES.submissionDeadline,
        Icon: EventNoteOutlinedIcon,
        needsPeriod: true,
    },
    {
        value: 'attachments',
        label: MESSAGES.attachments,
        Icon: AttachFileIcon,
        needsSavedForm: true,
    },
    {
        value: 'filters',
        label: MESSAGES.predefinedFilters,
        Icon: FilterListIcon,
        needsSavedForm: true,
    },
];

const getVisibleTabs = (isNew: boolean, formHasPeriod: boolean): TabConfig[] =>
    TABS.filter(
        ({ needsSavedForm, needsPeriod }) =>
            (!needsSavedForm || !isNew) && (!needsPeriod || formHasPeriod),
    );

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
    const [tab, setTab] = useState<Tab>((params.tab as Tab) || DEFAULT_TAB);
    const redirectToReplace = useRedirectToReplace();
    const redirectTo = useRedirectTo();
    const { formatMessage } = useSafeIntl();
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
                setTab('versions');
                redirectToReplace(baseUrls.formDetail, {
                    formId: String(savedForm.id),
                    tab: 'versions',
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

    const handleChangeTab = useCallback(
        (newTab: Tab) => {
            setTab(newTab);
            redirectToReplace(baseUrls.formDetail, { ...params, tab: newTab });
        },
        [params, redirectToReplace],
    );
    const handleTabsChange = useCallback(
        (_event: SyntheticEvent, newTab: Tab) => handleChangeTab(newTab),
        [handleChangeTab],
    );

    const formHasPeriod = hasPeriod(values.period_type);
    const tabs = useMemo(
        () => getVisibleTabs(isNew, formHasPeriod),
        [isNew, formHasPeriod],
    );
    const activeTab = tabs.some(({ value }) => value === tab)
        ? tab
        : DEFAULT_TAB;
    const isFormReady =
        !isFormLoading &&
        !isSubmitting &&
        savedValues.id === (form?.id ?? null);
    useEffect(() => {
        if (isFormReady && activeTab !== tab) {
            handleChangeTab(activeTab);
        }
    }, [isFormReady, activeTab, tab, handleChangeTab]);
    const formId = parseInt(params.formId, 10);
    return (
        <>
            <TopBar
                title={formatMessage(
                    isNew ? MESSAGES.createForm : MESSAGES.detailTitle,
                )}
                displayBackButton
                goBack={() => redirectTo(baseUrls.forms)}
            />
            {(isFormLoading || isSubmitting) && <LoadingSpinner />}
            <GreyPageWrapper
                maxWidth="md"
                title={
                    <FormDetailHeaderTitle
                        name={values.name}
                        isModified={dirty}
                    />
                }
                actions={
                    <FormDetailHeaderActions
                        formId={isNew ? undefined : formId}
                        cancelDisabled={!isNew && !dirty}
                        saveDisabled={!dirty || !isValid || isSubmitting}
                        onCancel={handleCancel}
                        onSave={handleSubmit}
                    />
                }
            >
                <Tabs
                    value={activeTab}
                    onChange={handleTabsChange}
                    sx={styles.tabs}
                >
                    {tabs.map(({ value, label, Icon }) => (
                        <Tab
                            key={value}
                            value={value}
                            label={formatMessage(label)}
                            iconPosition="start"
                            icon={<Icon />}
                        />
                    ))}
                </Tabs>
                {activeTab === 'details' && (
                    <FormForm
                        values={values}
                        setFieldValue={onChange}
                        getErrors={getErrors}
                        savedValues={savedValues}
                    />
                )}
                {activeTab === 'submission_deadline' && (
                    <FormSubmissionDeadline
                        values={values}
                        setFieldValue={onChange}
                        getErrors={getErrors}
                        formId={isNew ? undefined : formId}
                        hasPeriod={formHasPeriod}
                        savedPromptnessPeriodType={
                            savedValues.track_promptness
                                ? savedValues.period_type
                                : undefined
                        }
                    />
                )}
                {!isNew && (
                    <>
                        {activeTab === 'versions' && (
                            <FormVersions
                                periodType={values.period_type || undefined}
                                formId={formId}
                                params={params}
                            />
                        )}
                        {activeTab === 'attachments' && (
                            <FormAttachments params={params} />
                        )}
                        {activeTab === 'filters' && (
                            <FormPredefinedFilters params={params} />
                        )}
                    </>
                )}
            </GreyPageWrapper>
        </>
    );
};

export default FormDetail;

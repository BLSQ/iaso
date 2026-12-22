import React, {
    FunctionComponent,
    SyntheticEvent,
    useCallback,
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
import { FormPeriodDeadline } from './components/FormPeriodDeadline';
import FormVersions from './components/FormVersionsComponent';
import { CR_MODE_NONE } from './constants';
import { useSaveForm } from './hooks/useSaveForm';
import MESSAGES from './messages';
import { useGetForm } from './requests';
import { Form, FormParams, FormValues } from './types/forms';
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
    | 'period_deadline'
    | 'versions'
    | 'attachments'
    | 'filters';

type TabConfig = {
    value: Tab;
    label: IntlMessage;
    Icon: typeof TuneIcon;
};

const DETAILS_TAB: TabConfig = {
    value: 'details',
    label: MESSAGES.details,
    Icon: TuneIcon,
};

// These tabs need a saved form to be attached to.
const SAVED_FORM_TABS: TabConfig[] = [
    {
        value: 'period_deadline',
        label: MESSAGES.periodDeadlineTab,
        Icon: EventNoteOutlinedIcon,
    },
    { value: 'versions', label: MESSAGES.versions, Icon: LayersOutlinedIcon },
    { value: 'attachments', label: MESSAGES.attachments, Icon: AttachFileIcon },
    {
        value: 'filters',
        label: MESSAGES.predefinedFilters,
        Icon: FilterListIcon,
    },
];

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
    const goToPeriodDeadline = useCallback(
        () => handleChangeTab('period_deadline'),
        [handleChangeTab],
    );

    const tabs = isNew ? [DETAILS_TAB] : [DETAILS_TAB, ...SAVED_FORM_TABS];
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
                <Tabs value={tab} onChange={handleTabsChange} sx={styles.tabs}>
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
                {tab === 'details' && (
                    <FormForm
                        values={values}
                        setFieldValue={onChange}
                        getErrors={getErrors}
                        onEditPeriodType={
                            isNew ? undefined : goToPeriodDeadline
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
            </GreyPageWrapper>
        </>
    );
};

export default FormDetail;

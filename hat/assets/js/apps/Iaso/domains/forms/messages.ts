import { IntlMessage } from 'bluesquare-components';
import { defineMessages } from 'react-intl';

const MESSAGES: Record<string, IntlMessage> = defineMessages({
    title: {
        defaultMessage: 'Forms',
        id: 'iaso.forms.title',
    },
    pages: {
        defaultMessage: 'Embedded links',
        id: 'iaso.pages.title',
    },
    detailTitle: {
        defaultMessage: 'Form',
        id: 'iaso.instance.formShort',
    },
    statsTitle: {
        defaultMessage: 'Form Stats',
        id: 'iaso.forms.stats.title',
    },
    createForm: {
        defaultMessage: 'Create form',
        id: 'iaso.forms.create',
    },
    newForm: {
        defaultMessage: 'New form',
        id: 'iaso.forms.newForm',
    },
    periodDeadlineTab: {
        defaultMessage: 'Period & Deadline',
        id: 'iaso.forms.label.period_deadline',
    },
    createFormVersion: {
        defaultMessage: 'Create version',
        id: 'iaso.formversions.create',
    },
    noForm: {
        defaultMessage: 'No form',
        id: 'iaso.orgUnits.forms.noData',
    },
    addForm: {
        id: 'iaso.orgUnits.addForm',
        defaultMessage: 'Add form',
    },
    actions: {
        defaultMessage: 'Action(s)',
        id: 'iaso.label.actions',
    },
    ok: {
        id: 'iaso.label.ok',
        defaultMessage: 'OK',
    },
    name: {
        id: 'iaso.forms.name',
        defaultMessage: 'Name',
    },
    org_unit_type_id: {
        id: 'iaso.forms.org_unit_type_id',
        defaultMessage: 'Org unit type',
    },
    sourceorigin: {
        id: 'iaso.label.sourceorigin',
        defaultMessage: 'Origin source',
    },
    source: {
        id: 'iaso.forms.source',
        defaultMessage: 'Source',
    },
    parent: {
        defaultMessage: 'Parent(s)',
        id: 'iaso.orgUnits.parentsMulti',
    },
    level: {
        id: 'iaso.forms.level',
        defaultMessage: 'Level',
    },
    source_ref: {
        id: 'iaso.forms.source_ref',
        defaultMessage: 'External reference',
    },
    viewInstances: {
        id: 'iaso.forms.viewInstances',
        defaultMessage: 'View submission(s)',
    },
    created_at: {
        id: 'iaso.forms.created_at',
        defaultMessage: 'Created',
    },
    update: {
        id: 'iaso.forms.update',
        defaultMessage: 'Update form',
    },
    deleted_at: {
        id: 'iaso.forms.deleted_at',
        defaultMessage: 'Deleted',
    },
    updateFormVersion: {
        id: 'iaso.formversions.update',
        defaultMessage: 'Update version {version_id}',
    },
    dhis2Mappings: {
        id: 'iaso.label.dhis2Mappings',
        defaultMessage: 'DHIS2 mappings',
    },
    formAI: {
        id: 'iaso.formAI.title',
        defaultMessage: 'Form AI',
    },
    openInFormAI: {
        id: 'iaso.forms.openInFormAI',
        defaultMessage: 'Open in Form AI',
    },
    deleteFormTitle: {
        id: 'iaso.forms.dialog.deleteFormTitle',
        defaultMessage: 'Are you sure you want to delete this form?',
    },
    deleteFormText: {
        id: 'iaso.forms.dialog.deleteFormText',
        defaultMessage: 'This operation cannot be undone.',
    },
    restoreFormTooltip: {
        defaultMessage: 'Restore form',
        id: 'iaso.forms.restore.tooltip',
    },
    edit: {
        id: 'iaso.label.edit',
        defaultMessage: 'Edit',
    },
    delete: {
        id: 'iaso.label.delete',
        defaultMessage: 'Delete',
    },
    latest_version_files: {
        defaultMessage: 'Latest version',
        id: 'iaso.forms.latest_version_files',
    },
    form_id: {
        defaultMessage: 'Form id',
        id: 'iaso.forms.form_id',
    },
    type: {
        defaultMessage: 'Type',
        id: 'iaso.forms.type',
    },
    records: {
        defaultMessage: 'Submission(s)',
        id: 'iaso.forms.records',
    },
    instance_updated_at: {
        id: 'iaso.forms.instance_updated_at',
        defaultMessage: 'Last submission',
    },
    updated_at: {
        id: 'iaso.forms.updated_at',
        defaultMessage: 'Updated',
    },
    created_by: {
        id: 'iaso.forms.created_by',
        defaultMessage: 'Created by',
    },
    updated_by: {
        id: 'iaso.forms.updated_by',
        defaultMessage: 'Updated by',
    },
    subSource: {
        id: 'iaso.forms.subSource',
        defaultMessage: 'Sub-Source',
    },
    snis: {
        id: 'iaso.forms.source.snis',
        defaultMessage: 'SNIS',
    },
    ucla: {
        id: 'iaso.forms.source.ucla',
        defaultMessage: 'UCLA',
    },
    pnltha: {
        id: 'iaso.forms.source.pnltha',
        defaultMessage: 'PNLTHA',
    },
    derivated: {
        id: 'iaso.forms.source.derivated',
        defaultMessage: 'Derivated from actual data',
    },
    aliases: {
        id: 'iaso.forms.aliases',
        defaultMessage: 'Aliases',
    },
    status: {
        id: 'iaso.forms.status',
        defaultMessage: 'Status',
    },
    validationStatus: {
        id: 'iaso.forms.validationStatus',
        defaultMessage: 'Validation status',
    },
    showDeleted: {
        id: 'iaso.forms.showDeleted',
        defaultMessage: 'Show deleted',
    },
    onlyDeleted: {
        id: 'iaso.forms.onlyDeleted',
        defaultMessage: 'Show only Deleted',
    },
    hasInstances: {
        id: 'iaso.forms.hasInstances',
        defaultMessage: 'Form submissions',
    },
    yes: {
        id: 'iaso.forms.yes',
        defaultMessage: 'Yes',
    },
    no: {
        id: 'iaso.forms.no',
        defaultMessage: 'No',
    },
    validated: {
        id: 'iaso.forms.valid',
        defaultMessage: 'Valid',
    },
    rejected: {
        id: 'iaso.forms.rejectedCap',
        defaultMessage: 'Rejected',
    },
    notValidated: {
        id: 'iaso.forms.notValidated',
        defaultMessage: 'Not validated',
    },
    both: {
        id: 'iaso.forms.both',
        defaultMessage: 'Validated and not validated',
    },
    all: {
        id: 'iaso.forms.all',
        defaultMessage: 'All',
    },
    new: {
        id: 'iaso.forms.newCap',
        defaultMessage: 'New',
    },
    Prov: {
        id: 'iaso.province',
        defaultMessage: 'Province',
    },
    ZS: {
        id: 'iaso.zone',
        defaultMessage: 'Health zone',
    },
    AS: {
        id: 'iaso.area',
        defaultMessage: 'Health area',
    },
    'Hosp.': {
        id: 'iaso.hospital',
        defaultMessage: 'Hospital',
    },
    CDS: {
        id: 'iaso.CDS',
        defaultMessage: 'Health centre',
    },
    SSC: {
        id: 'iaso.SSC',
        defaultMessage: 'Community Health Site',
    },
    with: {
        id: 'iaso.label.with',
        defaultMessage: 'With',
    },
    without: {
        id: 'iaso.label.without',
        defaultMessage: 'Without',
    },
    duplicates: {
        id: 'iaso.label.duplicates',
        defaultMessage: 'Duplicates',
    },
    device: {
        id: 'iaso.forms.device',
        defaultMessage: 'Device',
    },
    deviceOwnership: {
        id: 'iaso.forms.deviceOwnership',
        defaultMessage: 'Device ownership',
    },
    validator: {
        id: 'iaso.label.validator',
        defaultMessage: 'Validator',
    },
    algo: {
        id: 'iaso.label.algorithm',
        defaultMessage: 'Algorithm',
    },
    algoRun: {
        id: 'iaso.label.algorithmsRuns',
        defaultMessage: 'Algorithms runs',
    },
    score: {
        id: 'iaso.label.similarity_score',
        defaultMessage: 'Similarity score',
    },
    locationLimit: {
        id: 'iaso.map.locationLimit',
        defaultMessage: 'Map results limit',
    },
    short_name: {
        id: 'iaso.orgUnits.shortName',
        defaultMessage: 'Short name',
    },
    json_logic: {
        id: 'iaso.form.jsonLogic',
        defaultMessage: 'JSON Logic',
    },
    parent_name: {
        id: 'iaso.orgUnits.parent_name',
        defaultMessage: 'Parent name',
    },
    org_unit_type_name: {
        id: 'iaso.orgUnits.orgUnitsTypes',
        defaultMessage: 'Organisation unit type',
    },
    latitude: {
        id: 'iaso.label.latitude',
        defaultMessage: 'Latitude',
    },
    longitude: {
        id: 'iaso.label.longitude',
        defaultMessage: 'Longitude',
    },
    geo_json: {
        id: 'iaso.label.geo_json',
        defaultMessage: 'Geo json shape',
    },
    profile: {
        id: 'iaso.label.user',
        defaultMessage: 'User',
    },
    formVersions: {
        id: 'iaso.instances.formVersions',
        defaultMessage: 'Form versions',
    },
    version: {
        id: 'iaso.label.version',
        defaultMessage: 'Version',
    },
    versions: {
        id: 'iaso.label.versions',
        defaultMessage: 'Versions',
    },
    catchment: {
        id: 'iaso.label.catchment',
        defaultMessage: 'Catchment',
    },
    simplified_geom: {
        id: 'iaso.forms.shape',
        defaultMessage: 'Shape',
    },
    group: {
        id: 'iaso.label.group',
        defaultMessage: 'Group',
    },
    groups: {
        id: 'iaso.label.groups',
        defaultMessage: 'Groups',
    },
    periods: {
        id: 'iaso.label.periods',
        defaultMessage: 'Periods',
    },
    year: {
        id: 'iaso.label.year',
        defaultMessage: 'Years',
    },
    quarter: {
        id: 'iaso.label.quarter',
        defaultMessage: 'Quarter',
    },
    month: {
        id: 'iaso.label.month',
        defaultMessage: 'Month',
    },
    six_month: {
        id: 'iaso.label.six_month',
        defaultMessage: 'Semester',
    },
    save: {
        id: 'iaso.label.save',
        defaultMessage: 'Save',
    },
    cancel: {
        id: 'iaso.label.cancel',
        defaultMessage: 'Cancel',
    },
    xls_form_file: {
        id: 'iaso.label.xls_form_file',
        defaultMessage: 'XLSForm file',
    },
    periodType: {
        id: 'iaso.label.periodType',
        defaultMessage: 'Period type',
    },
    periodsBeforeAllowed: {
        id: 'iaso.label.periodsBeforeAllowed',
        defaultMessage: 'Allowed periods before',
    },
    periodsAfterAllowed: {
        id: 'iaso.label.periodsAfterAllowed',
        defaultMessage: 'Allowed periods after',
    },
    promptness: {
        id: 'iaso.promptness.title',
        defaultMessage: 'Promptness',
    },
    promptnessGracePeriodDays: {
        id: 'iaso.label.promptnessGracePeriodDays',
        defaultMessage: 'Promptness grace period (days)',
    },
    promptnessGracePeriodDaysInfo: {
        id: 'iaso.forms.promptnessGracePeriodDaysInfo',
        defaultMessage:
            'Number of days after the end of the period during which submissions are still considered on time',
    },
    singlePerPeriod: {
        id: 'iaso.label.singlePerPeriod',
        defaultMessage: 'Single per period',
    },
    projects: {
        id: 'iaso.label.projects',
        defaultMessage: 'Projects',
    },
    shape: {
        id: 'iaso.forms.shape',
        defaultMessage: 'Shape',
    },
    location: {
        id: 'iaso.forms.location',
        defaultMessage: 'Location',
    },
    orgUnitsTypes: {
        id: 'iaso.label.orgUnitsTypes',
        defaultMessage: 'Org unit types',
    },
    orgUnitsGroups: {
        id: 'iaso.label.orgUnitsGroups',
        defaultMessage: 'Org unit groups',
    },
    orgUnitGroupsInfo: {
        id: 'iaso.forms.orgUnitGroupsInfo',
        defaultMessage:
            'You need to select at least one project to see the list of available org unit groups',
    },
    deviceField: {
        id: 'iaso.label.deviceField',
        defaultMessage: 'Device field',
    },
    locationField: {
        id: 'iaso.label.locationField',
        defaultMessage: 'Location field',
    },
    derived: {
        id: 'iaso.label.derived',
        defaultMessage: 'Deduced from another form',
    },
    displayPassword: {
        id: 'iaso.label.displayPassword',
        defaultMessage: 'Display the pasword',
    },
    noOptions: {
        id: 'iaso.label.noOptions',
        defaultMessage: 'No result found',
    },
    planning: {
        id: 'iaso.label.planning',
        defaultMessage: 'Planning',
    },
    textSearch: {
        id: 'iaso.forms.textSearch',
        defaultMessage: 'Text search',
    },
    search: {
        defaultMessage: 'Search',
        id: 'iaso.label.search',
    },
    from: {
        id: 'iaso.label.from',
        defaultMessage: 'From',
    },
    to: {
        id: 'iaso.label.to',
        defaultMessage: 'to',
    },
    onlyDirectChildren: {
        id: 'iaso.orgUnits.onlyDirectChildren',
        defaultMessage: 'Only Direct children',
    },
    launcher: {
        defaultMessage: 'Launcher',
        id: 'iaso.label.launcher',
    },
    sourceoriginversion: {
        id: 'iaso.label.sourceoriginversion',
        defaultMessage: 'Origin source version',
    },
    sourcedestination: {
        id: 'iaso.label.sourcedestination',
        defaultMessage: 'Destination source',
    },
    sourcedestinationversion: {
        id: 'iaso.label.sourcedestinationversion',
        defaultMessage: 'Destination source version',
    },
    startPeriod: {
        id: 'iaso.label.startPeriod',
        defaultMessage: 'Start period',
    },
    endPeriod: {
        id: 'iaso.label.endPeriod',
        defaultMessage: 'end period',
    },
    singlePerPeriodSelect: {
        id: 'iaso.form.label.singlePerPeriodSelect',
        defaultMessage: 'Please select an answer',
    },
    fields: {
        id: 'iaso.form.label.fields',
        defaultMessage: 'Default fields to display',
    },
    summaryFields: {
        id: 'iaso.form.label.summaryFields',
        defaultMessage: 'Summary fields',
    },
    summaryFieldsHelp: {
        id: 'iaso.form.label.summaryFieldsHelp',
        defaultMessage:
            'Questions shown by default in the submission details. The other questions are shown on demand.',
    },
    restrictPii: {
        id: 'iaso.form.label.restrictPii',
        defaultMessage:
            'This form contains personal data (PII): hide the questions not listed below to users without the PII permission',
    },
    nonPiiFields: {
        id: 'iaso.form.label.nonPiiFields',
        defaultMessage: 'Questions without personal data (non-PII)',
    },
    nonPiiFieldsHelp: {
        id: 'iaso.form.label.nonPiiFieldsHelp',
        defaultMessage:
            'Only these questions are shown to users without the "View personal data (PII) in submissions" permission. Any question not listed is treated as personal data.',
    },
    showAdvancedSettings: {
        id: 'iaso.form.label.showAdvancedSettings',
        defaultMessage: 'Show advanced settings',
    },
    hideAdvancedSettings: {
        id: 'iaso.form.label.hideAdvancedSettings',
        defaultMessage: 'Hide advanced settings',
    },
    withShape: {
        id: 'iaso.label.withShape',
        defaultMessage: 'With territory only',
    },
    withLocation: {
        id: 'iaso.label.withLocation',
        defaultMessage: 'With point only',
    },
    anyGeography: {
        id: 'iaso.label.anyGeography',
        defaultMessage: 'With point or territory',
    },
    geographicalData: {
        id: 'iaso.label.geographicalData',
        defaultMessage: 'Geographical data',
    },
    noGeographicalData: {
        id: 'iaso.label.noGeographicalData',
        defaultMessage: 'Without geography',
    },
    validateXlsForm: {
        id: 'iaso.label.validateXLSForm',
        defaultMessage: 'Validate your Form beforehand using the ',
    },
    validateXLSFormLink: {
        id: 'iaso.label.validateXLSFormLink',
        defaultMessage: 'online tool',
    },
    sources: {
        id: 'iaso.label.sources',
        defaultMessage: 'Sources',
    },
    noSources: {
        id: 'iaso.orgUnits.sources.noData',
        defaultMessage: 'No source',
    },
    addSource: {
        id: 'iaso.orgUnits.addSource',
        defaultMessage: 'Add source',
    },
    sourcesHelperText: {
        id: 'iaso.orgUnits.sourcesHelperText',
        defaultMessage: 'Linked org units',
    },
    formsHelperText: {
        id: 'iaso.orgUnits.formsHelperText',
        defaultMessage: 'Form submissions',
    },
    downloadXml: {
        id: 'iaso.label.downloadXml',
        defaultMessage: 'Download XML',
    },
    requiredField: {
        id: 'iaso.forms.error.fieldRequired',
        defaultMessage: 'This field is required',
    },
    forbiddenChars: {
        id: 'iaso.label.forbiddenChars',
        defaultMessage: 'Forbidden characters: "&", "/","?"," "" " and "%"',
    },
    formChangeLog: {
        id: 'iaso.form.label.formChangeLog',
        defaultMessage: 'Link to changes log',
    },
    attachments: {
        id: 'iaso.form.attachments',
        defaultMessage: 'Attachments',
    },
    attachment: {
        id: 'iaso.form.attachment',
        defaultMessage: 'Attachment',
    },
    predefinedFilters: {
        id: 'iaso.form.predefinedFilters',
        defaultMessage: 'Predefined filters',
    },
    file: {
        id: 'iaso.instance.file',
        defaultMessage: 'File',
    },
    deleteAttachment: {
        id: 'iaso.label.deleteAttachment',
        defaultMessage: 'Delete attachment : {attachmentName}',
    },
    deletePredefinedFilter: {
        id: 'iaso.label.deletePredefinedFilter',
        defaultMessage: 'Delete predefined filter : {name}',
    },
    deleteWarning: {
        id: 'iaso.label.deleteWarning',
        defaultMessage: 'Are you sure you want to delete {name}?',
    },
    download: {
        id: 'iaso.label.download',
        defaultMessage: 'Download',
    },
    confirm: {
        id: 'iaso.mappings.confirm',
        defaultMessage: 'Confirm',
    },
    add: {
        id: 'iaso.form.add',
        defaultMessage: 'Add',
    },
    attachmentModalTitle: {
        id: 'iaso.attachments.attachmentModalTitle',
        defaultMessage: 'Upload file',
    },
    attachmentModalContent: {
        id: 'iaso.attachments.attachmentModalContent',
        defaultMessage:
            'If a file with the same name already exists, it will be overridden. Once a file is overridden, it cannot be recovered',
    },
    predefinedFiltersAddModalTitle: {
        id: 'iaso.form.predefinedFiltersAddModalTitle',
        defaultMessage: 'Add predefined filter',
    },
    predefinedFiltersEditModalTitle: {
        id: 'iaso.form.predefinedFiltersEditModalTitle',
        defaultMessage: 'Edit predefined filter',
    },
    uploadError: {
        id: 'iaso.attachments.uploadError',
        defaultMessage: 'Error uploading file',
    },
    uploadSuccess: {
        id: 'iaso.attachments.uploadSuccess',
        defaultMessage: 'File uploaded successfully',
    },
    addSubmissionForForm: {
        id: 'iaso.forms.addSubmissionForForm',
        defaultMessage: 'Add a submission for this form',
    },
    instanceCreationDialogTitle: {
        defaultMessage: 'Create submission',
        id: 'iaso.instance.instanceCreationDialogTitle',
    },
    geom: {
        id: 'iaso.forms.geom',
        defaultMessage: 'Coordinates',
    },
    path: {
        id: 'iaso.forms.path',
        defaultMessage: 'Path',
    },
    custom: {
        id: 'iaso.forms.custom',
        defaultMessage: 'Custom',
    },
    creator: {
        id: 'iaso.forms.creator',
        defaultMessage: 'Creator',
    },
    geom_ref: {
        id: 'iaso.forms.geom_ref',
        defaultMessage: 'Reference coordinates',
    },
    gps_source: {
        id: 'iaso.forms.gps_source',
        defaultMessage: 'Gps source',
    },
    sub_source: {
        id: 'iaso.forms.sub_source',
        defaultMessage: 'Sub source',
    },
    org_unit_type: {
        id: 'iaso.forms.org_unit_type',
        defaultMessage: 'Organisation unit type',
    },
    validation_status: {
        id: 'iaso.forms.validation_status',
        defaultMessage: 'Status',
    },
    legend: {
        id: 'iaso.forms.legend',
        defaultMessage: 'Legend',
    },
    createLegend: {
        defaultMessage: 'Create legend',
        id: 'iaso.forms.createLegend',
    },
    instance_defining: {
        id: 'iaso.forms.instance_defining',
        defaultMessage: 'Instance definition',
    },
    downloadTemplate: {
        id: 'iaso.forms.downloadTemplate',
        defaultMessage: 'XLSX template',
    },
    createdIn: {
        id: 'iaso.forms.createdIn',
        defaultMessage: 'Created in',
    },
    downloadXlsForm: {
        id: 'iaso.forms.downloadXlsForm',
        defaultMessage: 'Download XLSForm',
    },
    cr_mode_none: {
        id: 'iaso.form.cr_mode_none',
        defaultMessage: 'No change request',
    },
    cr_mode_if_reference_form: {
        id: 'iaso.form.cr_mode_if_reference_form',
        defaultMessage: 'Create change request if form is reference form',
    },
    changeRequestMode: {
        id: 'iaso.form.label.changeRequestMode',
        defaultMessage: 'Change request mode',
    },
    formDeleted: {
        id: 'iaso.form.formDeleted',
        defaultMessage: 'Form deleted',
    },
    formRestored: {
        id: 'iaso.form.formRestored',
        defaultMessage: 'Form restored',
    },
    downloadXLSandXML: {
        id: 'iaso.form.downloadXLSandXML',
        defaultMessage: 'Download XLS/XML',
    },
    validationErrorCount: {
        id: 'iaso.form.validationErrorCount',
        defaultMessage: '{count} validation error(s) found',
    },
    instances_count: {
        id: 'iaso.forms.instances_count',
        defaultMessage: 'Number of submissions',
    },
    instancesCountColumnWarning: {
        id: 'iaso.forms.instancesCountColumnWarning',
        defaultMessage: 'Including this column can make the API call very slow',
    },
    projectsInfo: {
        id: 'iaso.forms.projectsInfo',
        defaultMessage:
            'You need to select at least one project to see the list of available org unit types',
    },
    fetchPossibleFieldsError: {
        id: 'iaso.snackBar.fetchPossibleFieldsError',
        defaultMessage: 'An error occurred while fetching possible fields',
    },
    fitToFormsBounds: {
        id: 'iaso.orgUnits.fitToFormsBounds',
        defaultMessage: 'Fit map to submissions bounds',
    },
    showInstancesCount: {
        id: 'iaso.forms.showInstancesCount',
        defaultMessage: 'Show instance count',
    },
    queryTab: {
        id: 'blsq.queryBuilder.queryTab',
        defaultMessage: 'Query',
    },
    jsonTab: {
        id: 'blsq.queryBuilder.jsonTab',
        defaultMessage: 'Json',
    },
    infos: {
        defaultMessage: 'Informations',
        id: 'iaso.instance.infos',
    },
    noFormVersion: {
        id: 'iaso.forms.noFormVersion',
        defaultMessage: 'There is no version yet of your form',
    },
    validationWorkflow: {
        id: 'iaso.forms.validationWorkflow',
        defaultMessage: 'Validation workflow',
    },
    diffWarning: {
        id: 'iaso.formversions.diffWarning',
        defaultMessage:
            'This version introduces structural changes compared to version {versionId}. ' +
            'Removed or renamed questions will no longer appear in new submissions, and existing ' +
            'submissions may be missing those fields. Changed question types may make previously ' +
            'collected data unreadable.',
    },
    confirmRemovedQuestions: {
        id: 'iaso.formversions.confirmRemovedQuestions',
        defaultMessage: 'Confirm and save',
    },
    backToEdit: {
        id: 'iaso.formversions.backToEdit',
        defaultMessage: 'Back',
    },
    questionAdded: {
        id: 'iaso.formversions.questionAdded',
        defaultMessage: 'added',
    },
    questionRemoved: {
        id: 'iaso.formversions.questionRemoved',
        defaultMessage: 'removed or renamed',
    },
    questionModified: {
        id: 'iaso.formversions.questionModified',
        defaultMessage: 'type changed',
    },
    removedQuestionsSection: {
        id: 'iaso.formversions.removedQuestionsSection',
        defaultMessage: 'Removed or renamed questions ({count})',
    },
    modifiedQuestionsSection: {
        id: 'iaso.formversions.modifiedQuestionsSection',
        defaultMessage: 'Questions with changed type ({count})',
    },
    configurationImpacts: {
        id: 'iaso.formversions.configurationImpacts',
        defaultMessage: 'used in the configuration',
    },
    configurationImpactsSection: {
        id: 'iaso.formversions.configurationImpactsSection',
        defaultMessage:
            'Removed or changed questions used in the configuration ({count})',
    },
    configurationUsage: {
        id: 'iaso.formversions.configurationUsage',
        defaultMessage: 'Used in',
    },
    configurationTarget: {
        id: 'iaso.formversions.configurationTarget',
        defaultMessage: 'To check',
    },
    impactLocationField: {
        id: 'iaso.formversions.impactLocationField',
        defaultMessage: 'GPS location question of the form',
    },
    impactDeviceField: {
        id: 'iaso.formversions.impactDeviceField',
        defaultMessage: 'Device question of the form',
    },
    impactCorrelationField: {
        id: 'iaso.formversions.impactCorrelationField',
        defaultMessage:
            'Correlation question of the form: new submissions will fail to be processed',
    },
    impactLabelKey: {
        id: 'iaso.formversions.impactLabelKey',
        defaultMessage: 'Label of the submissions and entities',
    },
    impactPredefinedFilter: {
        id: 'iaso.formversions.impactPredefinedFilter',
        defaultMessage: 'Predefined filter',
    },
    impactEntityTypeListField: {
        id: 'iaso.formversions.impactEntityTypeListField',
        defaultMessage: "Column of the entity type's list",
    },
    impactEntityTypeDetailField: {
        id: 'iaso.formversions.impactEntityTypeDetailField',
        defaultMessage: "Field of the entity type's detail",
    },
    impactEntityTypeDuplicateField: {
        id: 'iaso.formversions.impactEntityTypeDuplicateField',
        defaultMessage: 'Duplicate search of the entity type',
    },
    impactStockRule: {
        id: 'iaso.formversions.impactStockRule',
        defaultMessage: 'Stock rule',
    },
    impactDhis2Mapping: {
        id: 'iaso.formversions.impactDhis2Mapping',
        defaultMessage: "Mapped to DHIS2, won't be mapped anymore",
    },
    impactFollowUpCondition: {
        id: 'iaso.formversions.impactFollowUpCondition',
        defaultMessage: 'Condition of follow-up {order}',
    },
    impactChangeMapping: {
        id: 'iaso.formversions.impactChangeMapping',
        defaultMessage: 'Change mapping {source} \u2192 {target}',
    },
    questionName: {
        id: 'iaso.formversions.questionName',
        defaultMessage: 'Name',
    },
    questionLabel: {
        id: 'iaso.formversions.questionLabel',
        defaultMessage: 'Label',
    },
    questionType: {
        id: 'iaso.formversions.questionType',
        defaultMessage: 'Type',
    },
    questionOldType: {
        id: 'iaso.formversions.questionOldType',
        defaultMessage: 'Previous type',
    },
    questionNewType: {
        id: 'iaso.formversions.questionNewType',
        defaultMessage: 'New type',
    },
    details: {
        id: 'iaso.label.details',
        defaultMessage: 'Details',
    },
    unsavedChanges: {
        id: 'iaso.forms.unsavedChanges',
        defaultMessage: 'Unsaved changes',
    },
    generalInformation: {
        id: 'iaso.forms.generalInformation',
        defaultMessage: 'General information',
    },
    projectsAndOrgUnits: {
        id: 'iaso.forms.projectsAndOrgUnits',
        defaultMessage: 'Projects & org units',
    },
    projectsAndOrgUnitsInfo: {
        id: 'iaso.forms.projectsAndOrgUnitsInfo',
        defaultMessage: 'Where this form can be collected.',
    },
    mapLegend: {
        id: 'iaso.forms.mapLegend',
        defaultMessage: 'Map legend',
    },
    mapLegendInfo: {
        id: 'iaso.forms.mapLegendInfo',
        defaultMessage: 'Colours used on the submissions map.',
    },
    advancedSettings: {
        id: 'iaso.forms.advancedSettings',
        defaultMessage: 'Advanced settings',
    },
    advancedSettingsInfo: {
        id: 'iaso.forms.advancedSettingsInfo',
        defaultMessage:
            'Technical fields, default columns, change requests and derivation.',
    },
    changePeriod: {
        id: 'iaso.forms.changePeriod',
        defaultMessage: 'Change',
    },
    submissions: {
        id: 'iaso.label.submissions',
        defaultMessage: 'Submissions',
    },
    history: {
        id: 'iaso.label.history',
        defaultMessage: 'History',
    },
    fieldsSection: {
        id: 'iaso.forms.fieldsSection',
        defaultMessage: 'Fields',
    },
    fieldsSectionInfo: {
        id: 'iaso.forms.fieldsSectionInfo',
        defaultMessage: 'Which questions the platform uses and shows',
    },
    personalDataAndWorkflow: {
        id: 'iaso.forms.personalDataAndWorkflow',
        defaultMessage: 'Personal data (PII) and workflow',
    },
    personalDataAndWorkflowInfo: {
        id: 'iaso.forms.personalDataAndWorkflowInfo',
        defaultMessage:
            'Who can see personal data and how submissions are processed',
    },
    editPeriodType: {
        id: 'iaso.forms.editPeriodType',
        defaultMessage: 'Edit the Period type',
    },
    periodSubmissionDeadline: {
        id: 'iaso.forms.periodSubmissionDeadline',
        defaultMessage: 'Period & submission deadline',
    },
    period: {
        id: 'iaso.label.period',
        defaultMessage: 'Period',
    },
    periodInfo: {
        id: 'iaso.forms.periodInfo',
        defaultMessage: 'How often this form is collected.',
    },
    singlePerPeriodInfo: {
        id: 'iaso.forms.singlePerPeriodInfo',
        defaultMessage: 'Only one submission allowed per org unit and period',
    },
    submissionDeadline: {
        id: 'iaso.forms.submissionDeadline',
        defaultMessage: 'Submission deadline',
    },
    submissionDeadlineInfo: {
        id: 'iaso.forms.submissionDeadlineInfo',
        defaultMessage: 'Used by promptness statistics.',
    },
    viewPromptness: {
        id: 'iaso.forms.viewPromptness',
        defaultMessage: 'View promptness',
    },
    trackPromptness: {
        id: 'iaso.forms.trackPromptness',
        defaultMessage: 'Track submission promptness',
    },
    trackPromptnessInfo: {
        id: 'iaso.forms.trackPromptnessInfo',
        defaultMessage:
            'Submissions are expected on the server within a number of days after the end of their collection period.',
    },
    trackPromptnessOffInfo: {
        id: 'iaso.forms.trackPromptnessOffInfo',
        defaultMessage:
            'When off, this form is excluded from promptness statistics.',
    },
    gracePeriodDaysInvalid: {
        id: 'iaso.forms.gracePeriodDaysInvalid',
        defaultMessage: 'Enter a number of days, 0 or more',
    },
    daysAfterPeriodEnd: {
        id: 'iaso.forms.daysAfterPeriodEnd',
        defaultMessage: 'Days after period end',
    },
    deadlineExample: {
        id: 'iaso.forms.deadlineExample',
        defaultMessage:
            'A submission for {period} is on time until {onTimeUntil} and late from {lateFrom}.',
    },
    resultingDeadlines: {
        id: 'iaso.forms.resultingDeadlines',
        defaultMessage: 'Resulting deadlines',
    },
    periodEnd: {
        id: 'iaso.forms.periodEnd',
        defaultMessage: 'Period end',
    },
    onTimeUntil: {
        id: 'iaso.forms.onTimeUntil',
        defaultMessage: 'On time until',
    },
    lateFrom: {
        id: 'iaso.forms.lateFrom',
        defaultMessage: 'Late from',
    },
    sortBy: {
        id: 'iaso.forms.attachments.sortBy',
        defaultMessage: 'Sort by',
    },
    sortByDate: {
        id: 'iaso.forms.attachments.sortByDate',
        defaultMessage: 'Sort by date',
    },
    sortByName: {
        id: 'iaso.forms.attachments.sortByName',
        defaultMessage: 'Sort by name',
    },
    sortAscending: {
        id: 'iaso.forms.attachments.sortAscending',
        defaultMessage: 'Ascending order',
    },
    sortDescending: {
        id: 'iaso.forms.attachments.sortDescending',
        defaultMessage: 'Descending order',
    },
    createdIn: {
        id: 'iaso.forms.createdIn',
        defaultMessage: 'Created in',
    },
    fileType: {
        id: 'iaso.forms.attachments.fileType',
        defaultMessage: 'File type',
    },
    allFiles: {
        id: 'iaso.forms.attachments.allFiles',
        defaultMessage: 'All files',
    },
    images: {
        id: 'iaso.label.images',
        defaultMessage: 'Images',
    },
    documents: {
        id: 'iaso.label.documents',
        defaultMessage: 'Documents',
    },
    audio: {
        id: 'iaso.forms.attachments.audio',
        defaultMessage: 'Audio',
    },
    videos: {
        id: 'iaso.label.videos',
        defaultMessage: 'Videos',
    },
    noAttachments: {
        id: 'iaso.forms.attachments.noAttachments',
        defaultMessage: 'No attachments',
    },
});

export default MESSAGES;

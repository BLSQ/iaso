import MESSAGES from './messages';

export const CR_MODE_NONE = 'CR_MODE_NONE';
export const CR_MODE_IF_REFERENCE_FORM = 'CR_MODE_IF_REFERENCE_FORM';
export const changeRequestModeOptions = [
    CR_MODE_NONE,
    CR_MODE_IF_REFERENCE_FORM,
].map(changeRequestMode => ({
    value: changeRequestMode,
    label: MESSAGES[changeRequestMode.toLowerCase() as keyof typeof MESSAGES],
}));

export const FORM_VERSIONS_DEFAULT_VISIBLE_COLUMNS = [
    'version_id',
    'created_at',
    'created_by__username',
    'updated_at',
    'updated_by__username',
];
export const FORM_VERSIONS_LOCKED_COLUMNS = ['version_id'];
export const FORM_VERSIONS_COLUMNS_SELECT_CONFIG = {
    defaultVisibleColumns: FORM_VERSIONS_DEFAULT_VISIBLE_COLUMNS,
    lockedColumns: FORM_VERSIONS_LOCKED_COLUMNS,
    fieldsParam: 'versionsFields',
};

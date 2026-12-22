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

export const ATTACHMENTS_SORT_FIELDS = {
    date: 'updated_at',
    name: 'name',
} as const;
export type AttachmentsSortField = keyof typeof ATTACHMENTS_SORT_FIELDS;
export const ATTACHMENTS_DEFAULT_ORDER = `-${ATTACHMENTS_SORT_FIELDS.date}`;

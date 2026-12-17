import { Theme } from '@mui/material/styles';
import moment from 'moment';
import { dateFormat } from 'Iaso/utils/dates';
import { BeneficiaryCategory, Filters } from './types';

// Colors of the nutrition programmes
export const programmeColor = (
    theme: Theme,
    programme?: string | null,
): string | undefined => {
    switch (programme) {
        case 'BSFP':
            return theme.palette.primary.main;
        case 'NSEP':
            return '#00838f';
        case 'TSFP':
            return '#ef6c00';
        case 'OTP':
        case 'OTP - Under 6':
            return theme.palette.error.main;
        default:
            return undefined;
    }
};

// MUAC thresholds: women (PLW) are malnourished under 23 cm, children under 12.5 (severely under 11.5)
export const muacColor = (
    theme: Theme,
    muac: number,
    programmeType?: string | null,
): string => {
    if (programmeType === 'PLW') {
        return muac >= 23
            ? theme.palette.success.main
            : theme.palette.error.main;
    }
    if (muac >= 12.5) return theme.palette.success.main;
    if (muac >= 11.5) return '#fbc02d';
    return theme.palette.error.main;
};

export const formatDate = (value?: string | null): string =>
    value ? moment(value).format('YYYY-MM-DD') : '';

export const formatDateTime = (value?: string | null): string =>
    value ? moment(value).format('YYYY-MM-DD HH:mm') : '';

export const whzColor = (theme: Theme, color?: string | null): string => {
    switch (color) {
        case 'Green':
            return theme.palette.success.main;
        case 'Yellow':
            return theme.palette.yellow.main;
        case 'Red':
            return theme.palette.error.main;
        default:
            return theme.palette.grey[500];
    }
};

const BAD_EXITS = ['death', 'defaulter', 'non_respondent'];
export const exitColor = (theme: Theme, exitType: string): string => {
    if (exitType === 'cured') return theme.palette.success.main;
    if (BAD_EXITS.includes(exitType)) return theme.palette.error.main;
    if (exitType.includes('transfer')) return theme.palette.primary.main;
    return theme.palette.warning.main;
};

export const DEFAULT_CATEGORIES: BeneficiaryCategory[] = [
    'new_admissions',
    'existing_followups',
];

// Whether `category` (separated by commas) is exactly the default categories, in any order
export const isDefaultCategories = (category?: string): boolean => {
    const selected = new Set((category ?? '').split(',').filter(Boolean));
    return (
        selected.size === DEFAULT_CATEGORIES.length &&
        DEFAULT_CATEGORIES.every(value => selected.has(value))
    );
};

// Default filters of the Beneficiary Export page: the new admitted and existing followups of the reporting period,
// from the 26th of last month until the 25th of the current month (or today, as no future date can be picked)
export const getDefaultFilters = (today = moment()): Filters => ({
    category: DEFAULT_CATEGORIES.join(','),
    visit_date_after: today
        .clone()
        .startOf('month')
        .subtract(1, 'month')
        .date(26)
        .format(dateFormat),
    visit_date_before: moment
        .min(today.clone(), today.clone().startOf('month').date(25))
        .format(dateFormat),
});

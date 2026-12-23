import React, { FunctionComponent, useCallback, useMemo } from 'react';
import Box from '@mui/material/Box/Box';
import { FiltersPanel, useRedirectTo } from 'bluesquare-components';
import type {
    FilterFieldDescriptor,
    FilterValues,
} from 'bluesquare-components';
import { Moment } from 'moment';
import { baseUrls } from 'Iaso/constants/urls';
import { SxStyles } from 'Iaso/types/general';
import {
    dateFormat,
    getLocaleDateFormat,
    getUrlParamDateObject,
} from 'Iaso/utils/dates';
import MESSAGES from '../../messages';
import { FormParams } from '../../types/forms';

const BAR = '& [data-test="active-filters-bar"]';
const CHIP = '[data-test^="active-filter-"]';

const styles = {
    root: {
        minWidth: 0,
        [BAR]: {
            flexWrap: 'nowrap',
            overflow: 'hidden',
        },
        [`${BAR} > *`]: {
            flexShrink: 0,
        },
        [`${BAR} > .MuiTypography-root, ${BAR} > ${CHIP}`]: {
            flexShrink: 1,
            minWidth: 0,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
        },
        [`${BAR} .MuiButton-root`]: {
            whiteSpace: 'nowrap',
        },
    },
} satisfies SxStyles;

const urlParamToDate = (date?: string): Moment | undefined =>
    date ? getUrlParamDateObject(date) : undefined;

const dateToUrlParam = (date?: Moment | null): string | undefined =>
    date?.isValid() ? date.format(dateFormat) : undefined;

const formatDateChip = (date?: Moment | null): string =>
    date?.isValid() ? date.format(getLocaleDateFormat('L')) : '';

const FIELDS: FilterFieldDescriptor[] = [
    {
        key: 'search',
        label: MESSAGES.search,
        type: 'search',
    },
    {
        key: 'createdIn',
        label: MESSAGES.createdIn,
        type: 'date',
        emptyValue: null,
        formatValue: formatDateChip,
    },
];

type Props = {
    params: FormParams;
};

export const FormAttachmentsFilters: FunctionComponent<Props> = ({
    params,
}) => {
    const redirectTo = useRedirectTo();

    const values: FilterValues = useMemo(
        () => ({
            search: params.search,
            createdIn: urlParamToDate(params.createdIn),
        }),
        [params.search, params.createdIn],
    );

    const handleApply = useCallback(
        (next: FilterValues) => {
            redirectTo(baseUrls.formDetail, {
                ...params,
                attachmentsPage: '1',
                search: next.search || undefined,
                createdIn: dateToUrlParam(next.createdIn),
            });
        },
        [params, redirectTo],
    );

    return (
        <Box sx={styles.root}>
            <FiltersPanel
                fields={FIELDS}
                values={values}
                onApply={handleApply}
            />
        </Box>
    );
};

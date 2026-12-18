import React, { FunctionComponent, useCallback, useMemo } from 'react';
import { FiltersPanel, useRedirectTo } from 'bluesquare-components';
import type {
    FilterFieldDescriptor,
    FilterFieldRenderContext,
    FilterValues,
} from 'bluesquare-components';
import { Moment } from 'moment';
import { UserAsyncSelect } from 'Iaso/components/filters/UserAsyncSelect';
import { useGetProfilesDropdown } from 'Iaso/domains/users/hooks/useGetProfilesDropdown';
import { DropdownOptions } from 'Iaso/types/utils';
import {
    dateFormat,
    getLocaleDateFormat,
    getUrlParamDateObject,
} from 'Iaso/utils/dates';
import MESSAGES from '../messages';

export type FormVersionsFiltersParams = {
    versionsCreatedBy?: string;
    versionsCreatedIn?: string;
};

const SECTIONS = [{ key: 'version', label: MESSAGES.version }];

const urlParamToDate = (date?: string): Moment | undefined =>
    date ? getUrlParamDateObject(date) : undefined;

const dateToUrlParam = (date?: Moment | null): string | undefined =>
    date?.isValid() ? date.format(dateFormat) : undefined;

const formatDateChip = (date?: Moment | null): string =>
    date?.isValid() ? date.format(getLocaleDateFormat('L')) : '';

type Props = {
    baseUrl: string;
    params: Record<string, any> & FormVersionsFiltersParams;
};

export const FormVersionsFilters: FunctionComponent<Props> = ({
    baseUrl,
    params,
}) => {
    const redirectTo = useRedirectTo();

    const selectedUsersQuery = useMemo(
        () =>
            params.versionsCreatedBy ? { ids: params.versionsCreatedBy } : {},
        [params.versionsCreatedBy],
    );
    const { data: selectedUsersData } = useGetProfilesDropdown({
        query: selectedUsersQuery,
        triggerWithEmptyQuery: false,
    });

    const selectedUsers = selectedUsersData as unknown as
        | DropdownOptions<number>[]
        | undefined;

    const values: FilterValues = useMemo(
        () => ({
            createdBy: params.versionsCreatedBy,
            createdIn: urlParamToDate(params.versionsCreatedIn),
        }),
        [params],
    );

    const handleApply = useCallback(
        (next: FilterValues) => {
            redirectTo(baseUrl, {
                ...params,
                page: '1',
                versionsCreatedBy: next.createdBy || undefined,
                versionsCreatedIn: dateToUrlParam(next.createdIn),
            });
        },
        [baseUrl, params, redirectTo],
    );

    const fields: FilterFieldDescriptor[] = useMemo(
        () => [
            {
                key: 'createdBy',
                label: MESSAGES.created_by,
                type: 'custom',
                section: 'version',
                formatValue: (value: string) =>
                    `${value}`
                        .split(',')
                        .map(
                            userId =>
                                selectedUsers?.find(
                                    user => `${user.value}` === userId,
                                )?.label ?? userId,
                        ),
                renderCustom: ({
                    value,
                    onChange,
                }: FilterFieldRenderContext) => (
                    <UserAsyncSelect
                        keyValue="createdBy"
                        label={MESSAGES.created_by}
                        filterUsers={value}
                        handleChange={(_key, newValue) =>
                            onChange(newValue || undefined)
                        }
                    />
                ),
            },
            {
                key: 'createdIn',
                label: MESSAGES.createdIn,
                type: 'date',
                section: 'version',
                emptyValue: null,
                formatValue: formatDateChip,
            },
        ],
        [selectedUsers],
    );

    return (
        <FiltersPanel
            fields={fields}
            sections={SECTIONS}
            values={values}
            onApply={handleApply}
        />
    );
};

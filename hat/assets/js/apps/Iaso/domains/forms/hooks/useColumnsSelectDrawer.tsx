import { useState, useMemo, useCallback, type ReactNode } from 'react';
import { useRedirectToReplace } from 'bluesquare-components';
import { Column } from 'bluesquare-components';
import { Option } from '../../../components/tables/ColumnSelectDrawer';
import { DEFAULT_VISIBLE_COLUMNS } from './useGetForms';

const EMPTY_COLUMN_WARNINGS: Record<string, string | ReactNode> = {};
const NO_LOCKED_COLUMNS: string[] = [];

type ColumnsSelectConfig = {
    defaultVisibleColumns?: string[];
    lockedColumns?: string[];
    fieldsParam?: string;
};

export const useColumnsSelectDrawer = (
    columns: Column[],
    params: object,
    baseUrl: string,
    warnings: Record<string, string | ReactNode> = EMPTY_COLUMN_WARNINGS,
    {
        defaultVisibleColumns = DEFAULT_VISIBLE_COLUMNS,
        lockedColumns = NO_LOCKED_COLUMNS,
        fieldsParam = 'fields',
    }: ColumnsSelectConfig = {},
): {
    options: Option[];
    setOptions: (options: Option[]) => void;
    visibleColumns: Column[];
    handleApplyOptions: () => void;
    isDisabled: boolean;
} => {
    const fieldsValue = (params as Record<string, string | undefined>)?.[
        fieldsParam
    ];
    const [visibleColumnsKeys, setVisibleColumnsKeys] = useState<string[]>(
        fieldsValue?.split(',') ?? defaultVisibleColumns,
    );

    const options = useMemo(() => {
        return columns
            .filter(column => column.id && column.id !== 'actions')
            .map(column => {
                const isLocked = lockedColumns.includes(column.id as string);
                return {
                    key: column.id,
                    label: column.Header,
                    active:
                        isLocked ||
                        (column.id && visibleColumnsKeys.includes(column.id)),
                    disabled: isLocked,
                    warning: column.id ? warnings[column.id] : undefined,
                };
            }) as Option[];
    }, [visibleColumnsKeys, columns, warnings, lockedColumns]);
    const setOptions = (options: Option[]) => {
        setVisibleColumnsKeys(
            options.filter(option => option.active).map(option => option.key),
        );
    };
    const fields = useMemo(() => {
        return [
            ...(fieldsValue?.split(',') ?? defaultVisibleColumns),
            ...lockedColumns,
            'actions',
        ];
    }, [fieldsValue, defaultVisibleColumns, lockedColumns]);
    const isDisabled =
        [...new Set(fields.filter(field => field !== 'actions'))]
            .sort()
            .join(',') ===
        [...new Set([...visibleColumnsKeys, ...lockedColumns])]
            .sort()
            .join(',');
    const visibleColumns = useMemo(() => {
        return columns.filter(
            column =>
                column.id === 'actions' ||
                (column.id && fields.includes(column.id)),
        );
    }, [columns, fields]);

    const redirectToReplace = useRedirectToReplace();
    const handleApplyOptions = useCallback(() => {
        redirectToReplace(baseUrl, {
            ...params,
            [fieldsParam]: visibleColumnsKeys.join(','),
        });
    }, [params, redirectToReplace, visibleColumnsKeys, baseUrl, fieldsParam]);
    return {
        options,
        setOptions,
        visibleColumns,
        handleApplyOptions,
        isDisabled,
    };
};

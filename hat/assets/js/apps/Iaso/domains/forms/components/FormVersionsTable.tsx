import React, { FunctionComponent } from 'react';
import Paper from '@mui/material/Paper/Paper';
import { TableToolbar } from 'bluesquare-components';
import { ColumnsSelectDrawer } from '../../../components/tables/ColumnSelectDrawer';
import { TableWithDeepLink } from '../../../components/tables/TableWithDeepLink';
import {
    getFormVersionsCellProps,
    useFormVersionsTableColumns,
} from '../config';
import { FORM_VERSIONS_COLUMNS_SELECT_CONFIG } from '../constants';
import { useColumnsSelectDrawer } from '../hooks/useColumnsSelectDrawer';
import { useGetFormVersions } from '../hooks/useGetFormVersions';

type Props = {
    baseUrl: string;
    formId: any;
    periodType: any;
    defaultPageSize?: number;
    params: Record<string, any>;
};

export const FormVersionsTable: FunctionComponent<Props> = ({
    baseUrl,
    params,
    formId,
    periodType,
    defaultPageSize = 20,
}) => {
    const columns = useFormVersionsTableColumns({
        formId,
        periodType,
    });
    const { data, isFetching: loading } = useGetFormVersions({
        formId,
        params,
    });
    const { visibleColumns, ...columnsSelect } = useColumnsSelectDrawer(
        columns,
        params,
        baseUrl,
        undefined,
        FORM_VERSIONS_COLUMNS_SELECT_CONFIG,
    );

    return (
        <Paper>
            <TableToolbar
                count={data?.count ?? 0}
                columnsSelect={
                    <ColumnsSelectDrawer
                        options={columnsSelect.options}
                        setOptions={columnsSelect.setOptions}
                        handleApplyOptions={columnsSelect.handleApplyOptions}
                        isDisabled={columnsSelect.isDisabled}
                        disabled={loading}
                        buttonType="icon"
                    />
                }
            />
            <TableWithDeepLink
                marginTop={false}
                elevation={0}
                baseUrl={baseUrl}
                params={params}
                data={data?.form_versions ?? []}
                count={data?.count ?? 0}
                showCount={false}
                pages={data?.pages ?? 0}
                columns={visibleColumns}
                cellProps={getFormVersionsCellProps}
                defaultSorted={[{ id: 'created_at', desc: true }]}
                extraProps={{
                    defaultPageSize: data?.limit ?? defaultPageSize,
                    periodType,
                    loading,
                }}
            />
        </Paper>
    );
};

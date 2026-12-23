import React, { FunctionComponent, useMemo } from 'react';
import Box from '@mui/material/Box';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { Count, useSafeIntl } from 'bluesquare-components';
import { TableWithDeepLink } from 'Iaso/components/tables/TableWithDeepLink';
import { baseUrls } from 'Iaso/constants/urls';
import { PredefinedFilterModal } from 'Iaso/domains/forms/components/PredefinedFilterModal';
import { useGetPredefinedFilters } from 'Iaso/domains/forms/hooks/useGetPredefinedFilters';
import { useSaveFormPredefinedFilter } from 'Iaso/domains/forms/hooks/useSaveFormPredefinedFilter';
import { useHumanReadableJsonLogicForForm } from 'Iaso/domains/workflows/hooks/useHumanReadableJsonLogicForForm';
import { SxStyles } from 'Iaso/types/general';
import {
    getPredefinedFiltersCellProps,
    useGetMainColumns,
    useGetActionColumns,
} from '../config/predefinedFilters';

import MESSAGES from '../messages';
import { FormParams } from '../types/forms';

const styles = {
    root: {
        mb: 2,
    },
    header: {
        px: 2.5,
        py: 1.5,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 2,
        borderBottom: 1,
        borderColor: 'divider',
    },
    actions: {
        flexShrink: 0,
        '& .MuiButton-root': { whiteSpace: 'nowrap' },
    },
} satisfies SxStyles;

export const defaultSorted = [{ id: 'updated_at', desc: false }];

type Props = {
    params: FormParams;
};

export const FormPredefinedFilters: FunctionComponent<Props> = ({ params }) => {
    const { data: predefinedFilters, isFetching: isFetchingPredefinedFilters } =
        useGetPredefinedFilters(params);

    const { mutateAsync: save, isLoading: isSaving } =
        useSaveFormPredefinedFilter();

    const getHumanReadableJsonLogic = useHumanReadableJsonLogicForForm(
        Number(params.formId),
    );
    const mainColumns = useGetMainColumns(getHumanReadableJsonLogic);
    const actionColumns = useGetActionColumns(
        save,
        isSaving,
        params,
        predefinedFilters?.count ?? 0,
    );
    const columns = useMemo(
        () => [...mainColumns, ...actionColumns],
        [mainColumns, actionColumns],
    );
    const { formatMessage } = useSafeIntl();
    return (
        <Paper sx={styles.root}>
            <Box sx={styles.header}>
                <Typography variant="body2" color="text.secondary">
                    {formatMessage(MESSAGES.predefinedFiltersDescription)}
                </Typography>
                <Stack
                    direction="row"
                    alignItems="center"
                    gap={2}
                    sx={styles.actions}
                >
                    {predefinedFilters && (
                        <Count count={predefinedFilters.count} />
                    )}
                    <PredefinedFilterModal
                        iconProps={{}}
                        save={save}
                        isSaving={isSaving}
                        form_id={Number(params.formId)}
                    />
                </Stack>
            </Box>
            <TableWithDeepLink
                marginTop={false}
                elevation={0}
                data={predefinedFilters?.form_predefined_filters ?? []}
                pages={predefinedFilters?.pages ?? 1}
                defaultSorted={defaultSorted}
                columns={columns}
                cellProps={getPredefinedFiltersCellProps}
                count={predefinedFilters?.count ?? 0}
                showCount={false}
                baseUrl={baseUrls.formDetail}
                params={params}
                paramsPrefix="predefinedFilters"
                extraProps={{
                    defaultPageSize: predefinedFilters?.limit ?? 20,
                    loading: isFetchingPredefinedFilters,
                    getHumanReadableJsonLogic,
                }}
            />
        </Paper>
    );
};

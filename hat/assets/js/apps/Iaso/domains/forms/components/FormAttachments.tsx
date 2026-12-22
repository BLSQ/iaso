import React, { FunctionComponent, useCallback } from 'react';
import Box from '@mui/material/Box/Box';
import Divider from '@mui/material/Divider/Divider';
import Paper from '@mui/material/Paper/Paper';
import Typography from '@mui/material/Typography/Typography';
import {
    Count,
    LoadingSpinner,
    Pagination,
    useRedirectToReplace,
    useSafeIntl,
} from 'bluesquare-components';
import { baseUrls } from 'Iaso/constants/urls';
import { SxStyles } from 'Iaso/types/general';
import { ATTACHMENTS_DEFAULT_ORDER } from '../constants';
import { useDeleteAttachment } from '../hooks/useDeleteAttachment';
import { useGetAttachments } from '../hooks/useGetAttachments';
import { useUploadAttachment } from '../hooks/useUploadAttachment';
import MESSAGES from '../messages';
import { FormParams } from '../types/forms';
import { AttachmentModal } from './AttachmentModal';
import { AttachmentCard } from './attachments/AttachmentCard';
import { AttachmentsSortControl } from './attachments/AttachmentsSortControl';
import { FileTypeTiles } from './attachments/FileTypeTiles';
import { FormAttachmentsFilters } from './attachments/FormAttachmentsFilters';

const DEFAULT_PAGE_SIZE = 20;

const styles = {
    tiles: { p: 2, mb: 2 },
    filtersRow: {
        display: 'flex',
        alignItems: 'center',
        gap: 2,
        mb: 2,
    },
    filters: { flexGrow: 1, minWidth: 0 },
    upload: {
        flexShrink: 0,
        '& .MuiButton-root': { whiteSpace: 'nowrap' },
    },
    paper: { position: 'relative' },
    header: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        px: 2,
        py: 1.5,
    },
    grid: {
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))',
        gap: 2,
        p: 2,
    },
    empty: { p: 4, textAlign: 'center', color: 'text.secondary' },
} satisfies SxStyles;

type Props = {
    params: FormParams;
};

export const FormAttachments: FunctionComponent<Props> = ({ params }) => {
    const { formatMessage } = useSafeIntl();
    const redirectToReplace = useRedirectToReplace();
    const { data: attachments, isFetching: isFetchingAttachments } =
        useGetAttachments(params);
    const { mutateAsync: upload, isLoading: isUploading } = useUploadAttachment(
        Number(params.formId),
    );
    const count = attachments?.count ?? 0;
    const { mutateAsync: deleteAttachment } = useDeleteAttachment(
        params,
        count,
    );

    const updateParams = useCallback(
        (newParams: Partial<FormParams>) =>
            redirectToReplace(baseUrls.formDetail, {
                ...params,
                ...newParams,
            }),
        [params, redirectToReplace],
    );
    const handleOrderChange = useCallback(
        (order: string) =>
            updateParams({ attachmentsOrder: order, attachmentsPage: '1' }),
        [updateParams],
    );
    const handlePaginationChange = useCallback(
        (key: string, value: number | string) =>
            key === 'pageSize'
                ? updateParams({
                      attachmentsPageSize: String(value),
                      attachmentsPage: '1',
                  })
                : updateParams({ attachmentsPage: String(value) }),
        [updateParams],
    );

    const results = attachments?.results ?? [];
    const page = Number(params.attachmentsPage ?? 1);
    const pageSize = Number(params.attachmentsPageSize ?? DEFAULT_PAGE_SIZE);
    return (
        <Box>
            <Paper sx={styles.tiles}>
                <FileTypeTiles params={params} />
            </Paper>
            <Box sx={styles.filtersRow}>
                <Box sx={styles.filters}>
                    <FormAttachmentsFilters params={params} />
                </Box>
                <Box sx={styles.upload}>
                    <AttachmentModal
                        iconProps={{}}
                        upload={upload}
                        isUploading={isUploading}
                    />
                </Box>
            </Box>
            <Paper sx={styles.paper}>
                {(isFetchingAttachments || isUploading) && (
                    <LoadingSpinner absolute />
                )}
                {count > 0 && (
                    <>
                        <Box sx={styles.header}>
                            <AttachmentsSortControl
                                order={
                                    params.attachmentsOrder ||
                                    ATTACHMENTS_DEFAULT_ORDER
                                }
                                onChange={handleOrderChange}
                            />
                            <Count count={count} />
                        </Box>
                        <Divider />
                    </>
                )}
                {results.length > 0 ? (
                    <Box sx={styles.grid}>
                        {results.map(attachment => (
                            <AttachmentCard
                                key={attachment.id}
                                attachment={attachment}
                                onDelete={deleteAttachment}
                            />
                        ))}
                    </Box>
                ) : (
                    <Typography
                        sx={{
                            ...styles.empty,
                            visibility: isFetchingAttachments
                                ? 'hidden'
                                : 'visible',
                        }}
                    >
                        {formatMessage(MESSAGES.noAttachments)}
                    </Typography>
                )}
                {count > 0 && (
                    <Pagination
                        count={count}
                        pages={attachments?.pages ?? 1}
                        pageIndex={page - 1}
                        rowsPerPage={pageSize}
                        onTableParamsChange={handlePaginationChange}
                        countOnTop
                        showCount={false}
                        selectCount={0}
                    />
                )}
            </Paper>
        </Box>
    );
};

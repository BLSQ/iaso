import React, { FunctionComponent } from 'react';
import { useSafeIntl } from 'bluesquare-components';

import { TableWithDeepLink } from 'Iaso/components/tables/TableWithDeepLink';
import { baseUrls } from 'Iaso/constants/urls';
import { useGetColumns } from '../config/attachments';
import { useGetAttachments } from '../hooks/useGetAttachments';

import { useUploadAttachment } from '../hooks/useUploadAttachment';
import MESSAGES from '../messages';
import { FormParams } from '../types/forms';
import { AttachmentModal } from './AttachmentModal';
import { FormSectionCard } from './FormSectionCard';

export const defaultSorted = [{ id: 'updated_at', desc: false }];

type Props = {
    params: FormParams;
};

export const FormAttachments: FunctionComponent<Props> = ({ params }) => {
    const { data: attachments, isFetching: isFetchingAttachments } =
        useGetAttachments(params);

    const { mutateAsync: upload, isLoading: isUploading } = useUploadAttachment(
        Number(params.formId),
    );
    const columns = useGetColumns(params, attachments?.count ?? 0);
    const { formatMessage } = useSafeIntl();
    return (
        <FormSectionCard
            title={formatMessage(MESSAGES.attachments)}
            disableContentPadding
            action={
                <AttachmentModal
                    iconProps={{}}
                    upload={upload}
                    isUploading={isUploading}
                />
            }
        >
            <TableWithDeepLink
                marginTop={false}
                elevation={0}
                data={attachments?.results ?? []}
                pages={attachments?.pages ?? 1}
                defaultSorted={defaultSorted}
                columns={columns}
                count={attachments?.count ?? 0}
                baseUrl={baseUrls.formDetail}
                params={params}
                paramsPrefix="attachments"
                extraProps={{ loading: isFetchingAttachments || isUploading }}
            />
        </FormSectionCard>
    );
};

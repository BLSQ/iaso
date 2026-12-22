import React, { FunctionComponent, useMemo, useState } from 'react';
import FileDownload from '@mui/icons-material/FileDownload';
import Settings from '@mui/icons-material/Settings';
import { ActionsCell, TableAction } from 'bluesquare-components';
import MESSAGES from '../messages';
import FormVersionsDialog from './FormVersionsDialogComponent';

type Props = {
    formVersion: {
        id: number;
        version_id: string;
        start_period: string | null;
        end_period: string | null;
        xls_file: string | null;
    };
    formId: number;
    periodType?: string;
};

export const FormVersionActions: FunctionComponent<Props> = ({
    formVersion,
    formId,
    periodType,
}) => {
    const [editDialogKey, setEditDialogKey] = useState(0);

    const actions: TableAction[] = useMemo(
        () => [
            {
                key: 'edit',
                label: MESSAGES.edit,
                icon: <Settings />,
                onClick: () => setEditDialogKey(key => key + 1),
            },
            {
                key: 'downloadXlsForm',
                label: MESSAGES.downloadXlsForm,
                icon: <FileDownload />,
                menu: true,
                href: formVersion.xls_file ?? undefined,
                download: true,
                hidden: !formVersion.xls_file,
            },
        ],
        [formVersion.xls_file],
    );

    return (
        <>
            <ActionsCell actions={actions} />
            {editDialogKey > 0 && (
                <FormVersionsDialog
                    key={editDialogKey}
                    defaultOpen
                    renderTrigger={() => <></>}
                    formVersion={formVersion}
                    periodType={periodType}
                    formId={formId}
                    titleMessage={{
                        ...MESSAGES.updateFormVersion,
                        values: { version_id: formVersion.version_id },
                    }}
                />
            )}
        </>
    );
};

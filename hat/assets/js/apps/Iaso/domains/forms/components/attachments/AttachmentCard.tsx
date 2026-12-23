import React, { FunctionComponent } from 'react';
import AudiotrackIcon from '@mui/icons-material/Audiotrack';
import DescriptionIcon from '@mui/icons-material/Description';
import ImageIcon from '@mui/icons-material/Image';
import InsertDriveFileIcon from '@mui/icons-material/InsertDriveFile';
import MovieIcon from '@mui/icons-material/Movie';
import PictureAsPdfIcon from '@mui/icons-material/PictureAsPdf';
import Box from '@mui/material/Box/Box';
import Card from '@mui/material/Card/Card';
import SvgIcon from '@mui/material/SvgIcon/SvgIcon';
import Typography from '@mui/material/Typography/Typography';
import { IconButton } from 'bluesquare-components';
import { DateTimeCell } from 'Iaso/components/Cells/DateTimeCell';
import DeleteDialog from 'Iaso/components/dialogs/DeleteDialogComponent';
import { SxStyles } from 'Iaso/types/general';
import {
    audioExtensions,
    formatFileSize,
    getFileName,
    getFileType,
} from 'Iaso/utils/filesUtils';
import MESSAGES from '../../messages';
import { FormAttachment } from '../../types/forms';

const styles = {
    card: { display: 'flex', flexDirection: 'column', height: '100%' },
    preview: {
        height: 96,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        backgroundColor: 'grey.100',
        color: 'grey.500',
    },
    previewIcon: { fontSize: 40 },
    content: { px: 1.5, pt: 1.5, pb: 1, flexGrow: 1 },
    meta: { color: 'text.secondary', display: 'block' },
    footer: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        px: 1.5,
        pb: 1,
    },
} satisfies SxStyles;

export const getAttachmentIcon = (name: string): typeof SvgIcon => {
    const fileName = getFileName(name);
    const extension = fileName.extension.toLowerCase();
    if (extension === 'pdf') return PictureAsPdfIcon;
    if (audioExtensions.includes(extension)) return AudiotrackIcon;
    switch (getFileType({ ...fileName, extension })) {
        case 'image':
            return ImageIcon;
        case 'video':
            return MovieIcon;
        case 'document':
            return DescriptionIcon;
        default:
            return InsertDriveFileIcon;
    }
};

type Props = {
    attachment: FormAttachment;
    onDelete: (id: number) => void;
};

export const AttachmentCard: FunctionComponent<Props> = ({
    attachment,
    onDelete,
}) => {
    const PreviewIcon = getAttachmentIcon(attachment.name);
    const uploadedAt = DateTimeCell({ value: attachment.updated_at });
    return (
        <Card variant="outlined" sx={styles.card}>
            <Box sx={styles.preview}>
                <PreviewIcon sx={styles.previewIcon} />
            </Box>
            <Box sx={styles.content}>
                <Typography variant="body2" noWrap title={attachment.name}>
                    {attachment.name}
                </Typography>
                <Typography variant="caption" sx={styles.meta}>
                    {uploadedAt}
                </Typography>
            </Box>
            <Box sx={styles.footer}>
                <Typography variant="caption" sx={styles.meta}>
                    {formatFileSize(attachment.file_size)}
                </Typography>
                <Box>
                    <IconButton
                        icon="download"
                        tooltipMessage={MESSAGES.download}
                        url={attachment.file}
                        download
                    />
                    <DeleteDialog
                        keyName={`attachment-${attachment.id}`}
                        titleMessage={{
                            ...MESSAGES.deleteAttachment,
                            values: { attachmentName: attachment.name },
                        }}
                        message={{
                            ...MESSAGES.deleteWarning,
                            values: { name: attachment.name },
                        }}
                        onConfirm={() => onDelete(attachment.id)}
                    />
                </Box>
            </Box>
        </Card>
    );
};

import React, { FunctionComponent, ReactNode, useCallback } from 'react';
import ImageIcon from '@mui/icons-material/Image';
import MovieIcon from '@mui/icons-material/Movie';
import MusicNoteIcon from '@mui/icons-material/MusicNote';
import PictureAsPdfIcon from '@mui/icons-material/PictureAsPdf';
import Box from '@mui/material/Box';
import { blue, purple, red, teal } from '@mui/material/colors';
import { useRedirectTo, useSafeIntl } from 'bluesquare-components';
import { CountTile, CountTiles } from 'Iaso/components/tiles/CountTiles';
import { baseUrls } from 'Iaso/constants/urls';
import { useGetAttachmentsCounts } from '../../hooks/useGetAttachments';
import MESSAGES from '../../messages';
import { AttachmentFileType, FormParams } from '../../types/forms';

type FileTypeKey = AttachmentFileType | 'all';

type FileType = {
    key: AttachmentFileType;
    label: { id: string; defaultMessage: string };
    icon: ReactNode;
    color: string;
};

export const ATTACHMENT_FILE_TYPES: FileType[] = [
    {
        key: 'image',
        label: MESSAGES.images,
        icon: <ImageIcon fontSize="inherit" />,
        color: blue[600],
    },
    {
        key: 'document',
        label: MESSAGES.documents,
        icon: <PictureAsPdfIcon fontSize="inherit" />,
        color: red[500],
    },
    {
        key: 'audio',
        label: MESSAGES.audio,
        icon: <MusicNoteIcon fontSize="inherit" />,
        color: purple[500],
    },
    {
        key: 'video',
        label: MESSAGES.videos,
        icon: <MovieIcon fontSize="inherit" />,
        color: teal[500],
    },
];

type Props = {
    params: FormParams;
};

export const FileTypeTiles: FunctionComponent<Props> = ({ params }) => {
    const { formatMessage } = useSafeIntl();
    const redirectTo = useRedirectTo();
    const { data: counts, isLoading } = useGetAttachmentsCounts(params);

    const handleChange = useCallback(
        (key: FileTypeKey) =>
            redirectTo(baseUrls.formDetail, {
                ...params,
                attachmentsPage: '1',
                fileType: key === 'all' ? undefined : key,
            }),
        [params, redirectTo],
    );

    const total = counts?.all ?? 0;
    const tiles: CountTile<FileTypeKey>[] = [
        {
            key: 'all',
            label: formatMessage(MESSAGES.allFiles),
            count: counts?.all,
            share: 1,
            accentColor: 'text.primary',
        },
        ...ATTACHMENT_FILE_TYPES.map(fileType => ({
            key: fileType.key,
            label: formatMessage(fileType.label),
            icon: (
                <Box
                    component="span"
                    sx={{ display: 'flex', color: fileType.color }}
                >
                    {fileType.icon}
                </Box>
            ),
            count: counts?.[fileType.key],
            share: total ? (counts?.[fileType.key] ?? 0) / total : 0,
            accentColor: fileType.color,
        })),
    ];

    return (
        <CountTiles<FileTypeKey>
            title={formatMessage(MESSAGES.fileType)}
            testIdPrefix="file-type-tile"
            tiles={tiles}
            selectedKey={params.fileType ?? 'all'}
            onChange={handleChange}
            isLoading={isLoading}
            tileWidth={120}
        />
    );
};

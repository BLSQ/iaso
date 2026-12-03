import React, { FunctionComponent } from 'react';
import Button from '@mui/material/Button/Button';
import CircularProgress from '@mui/material/CircularProgress/CircularProgress';
import { ExcellSvg, useSafeIntl } from 'bluesquare-components';
import { useDownloadButtonStyles } from 'Iaso/components/DownloadButtonsComponent';
import { DownloadOption } from 'Iaso/components/DownloadMenuButton';
import DOWNLOAD_MESSAGES from 'Iaso/components/DownloadMenuButton/messages';
import { useDownloadWithProgress } from 'Iaso/hooks/useDownloadWithProgress';

type Props = {
    option: DownloadOption;
    disabled?: boolean;
};

export const SingleExportButton: FunctionComponent<Props> = ({
    option,
    disabled = false,
}) => {
    const { formatMessage } = useSafeIntl();
    const classes = useDownloadButtonStyles();
    const { download, state } = useDownloadWithProgress();
    const isDownloading = state.status !== 'idle';
    return (
        <Button
            data-test={`${option.key}-export-button`}
            variant="outlined"
            color="primary"
            className={classes.button}
            disabled={disabled || isDownloading}
            onClick={() =>
                download(
                    option.url,
                    option.key,
                    `export.${option.extension ?? option.key}`,
                )
            }
        >
            {isDownloading ? (
                <CircularProgress size={20} className={classes.icon} />
            ) : (
                <ExcellSvg className={classes.icon} />
            )}
            {formatMessage(DOWNLOAD_MESSAGES.exportFormat, {
                format: option.label,
            })}
        </Button>
    );
};

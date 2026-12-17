import React, {
    FunctionComponent,
    ReactNode,
    useCallback,
    useState,
} from 'react';
import ArrowDropDownIcon from '@mui/icons-material/ArrowDropDown';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import DatasetOutlinedIcon from '@mui/icons-material/DatasetOutlined';
import FileDownloadIcon from '@mui/icons-material/FileDownload';
import PublicIcon from '@mui/icons-material/Public';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import CircularProgress from '@mui/material/CircularProgress/CircularProgress';
import IconButton from '@mui/material/IconButton/IconButton';
import ListItemIcon from '@mui/material/ListItemIcon/ListItemIcon';
import ListItemText from '@mui/material/ListItemText/ListItemText';
import Menu from '@mui/material/Menu/Menu';
import MenuItem from '@mui/material/MenuItem/MenuItem';
import Tooltip from '@mui/material/Tooltip/Tooltip';
import Typography from '@mui/material/Typography/Typography';
import { CsvSvg, ExcellSvg, useSafeIntl } from 'bluesquare-components';
import { defineMessages } from 'react-intl';
import {
    DownloadState,
    useDownloadWithProgress,
} from '../hooks/useDownloadWithProgress';

const MESSAGES = defineMessages({
    download: {
        id: 'iaso.label.download',
        defaultMessage: 'Download',
    },
    export: {
        id: 'iaso.label.export',
        defaultMessage: 'Export',
    },
    exportFormat: {
        id: 'iaso.label.exportFormat',
        defaultMessage: 'Export {format}',
    },
    preparing: {
        id: 'iaso.label.downloadPreparing',
        defaultMessage:
            'Preparing the file, this can take a while for big exports…',
    },
    downloadingPercent: {
        id: 'iaso.label.downloadingPercent',
        defaultMessage: 'Downloading: {percent}%',
    },
    downloadingSize: {
        id: 'iaso.label.downloadingSize',
        defaultMessage: 'Downloading: {size} MB',
    },
    parquetSimplifiedGeom: {
        id: 'iaso.label.parquetSimplifiedGeom',
        defaultMessage: 'Parquet (with simplified geometry)',
    },
});

export type DownloadOption = {
    // also used as the extension of the file when the server doesn't name it
    key: string;
    label: string;
    url: string;
    icon?: ReactNode;
    // extension of the file when different from the key (ex: several parquet options)
    extension?: string;
    // variants of the format (ex: parquet with groups), shown in a sub menu: the option itself is then not a download
    subOptions?: DownloadOption[];
};

export type DownloadFormat =
    | 'csv'
    | 'xlsx'
    | 'gpkg'
    | 'parquet'
    | 'parquet_simplified_geom';

/** the usual formats, with their label and icon */
export const useDownloadOption = (): ((
    format: DownloadFormat,
    url: string,
) => DownloadOption) => {
    const { formatMessage } = useSafeIntl();
    return useCallback(
        (format: DownloadFormat, url: string) => {
            switch (format) {
                case 'csv':
                    return { key: format, url, label: 'CSV', icon: <CsvSvg /> };
                case 'xlsx':
                    return {
                        key: format,
                        url,
                        label: 'XLSX',
                        icon: <ExcellSvg />,
                    };
                case 'gpkg':
                    return {
                        key: format,
                        url,
                        label: 'GPKG',
                        icon: <PublicIcon />,
                    };
                case 'parquet':
                    return {
                        key: format,
                        url,
                        label: 'Parquet',
                        icon: <DatasetOutlinedIcon />,
                    };
                case 'parquet_simplified_geom':
                    return {
                        key: format,
                        url,
                        extension: 'parquet',
                        label: formatMessage(MESSAGES.parquetSimplifiedGeom),
                        icon: <DatasetOutlinedIcon />,
                    };
                default:
                    throw new Error(`Unknown download format ${format}`);
            }
        },
        [formatMessage],
    );
};

type Props = {
    options: DownloadOption[];
    disabled?: boolean;
    buttonType?: 'button' | 'icon';
};

const getPercent = ({ loadedBytes, totalBytes }: DownloadState) =>
    totalBytes
        ? Math.min(100, Math.round((loadedBytes / totalBytes) * 100))
        : undefined;

const DownloadStatusText: FunctionComponent<{ state: DownloadState }> = ({
    state,
}) => {
    const { formatMessage } = useSafeIntl();
    if (state.status === 'idle') return null;
    const percent = getPercent(state);
    let text: string;
    if (state.status === 'preparing') {
        text = formatMessage(MESSAGES.preparing);
    } else if (percent !== undefined) {
        text = formatMessage(MESSAGES.downloadingPercent, {
            percent: `${percent}`,
        });
    } else {
        text = formatMessage(MESSAGES.downloadingSize, {
            size: (state.loadedBytes / 1024 / 1024).toFixed(1),
        });
    }
    return (
        <Typography variant="body2" color="textSecondary" role="status" mr={2}>
            {text}
        </Typography>
    );
};

/**
 * A small download icon button opening the list of the available formats. The file is downloaded through fetch: the
 * button is disabled during the download (the server can take a while to prepare big exports) and the progress
 * is shown on its left (so that the button, usually aligned on the right, doesn't move).
 */
export const DownloadMenuButton: FunctionComponent<Props> = ({
    options,
    disabled = false,
    buttonType = 'button',
}) => {
    const { formatMessage } = useSafeIntl();
    const { download, state } = useDownloadWithProgress();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [subMenu, setSubMenu] = useState<{
        anchor: HTMLElement;
        options: DownloadOption[];
    } | null>(null);
    const closeMenus = () => {
        setSubMenu(null);
        setAnchor(null);
    };
    const renderOption = (option: DownloadOption, inSubMenu = false) => (
        <MenuItem
            key={option.key}
            data-test={`download-option-${option.key}`}
            aria-haspopup={option.subOptions ? 'menu' : undefined}
            onClick={event => {
                if (option.subOptions) {
                    setSubMenu({
                        anchor: event.currentTarget,
                        options: option.subOptions,
                    });
                    return;
                }
                closeMenus();
                download(
                    option.url,
                    option.key,
                    `export.${option.extension ?? option.key}`,
                );
            }}
        >
            {option.icon && <ListItemIcon>{option.icon}</ListItemIcon>}
            <ListItemText>
                {inSubMenu
                    ? option.label
                    : formatMessage(MESSAGES.exportFormat, {
                          format: option.label,
                      })}
            </ListItemText>
            {option.subOptions && <ChevronRightIcon fontSize="small" />}
        </MenuItem>
    );
    const isDownloading = state.status !== 'idle';
    const percent =
        state.status === 'downloading' ? getPercent(state) : undefined;

    const spinner = (
        <CircularProgress
            size={20}
            variant={percent === undefined ? 'indeterminate' : 'determinate'}
            value={percent}
        />
    );
    return (
        <Box data-test="download-menu" display="flex" alignItems="center">
            <DownloadStatusText state={state} />
            {buttonType === 'icon' ? (
                <Tooltip title={formatMessage(MESSAGES.export)}>
                    <span>
                        <IconButton
                            data-test="download-menu-button"
                            color="primary"
                            size="small"
                            disabled={disabled || isDownloading}
                            onClick={event => setAnchor(event.currentTarget)}
                            aria-haspopup="menu"
                            aria-expanded={Boolean(anchor)}
                            aria-label={formatMessage(MESSAGES.export)}
                        >
                            {isDownloading ? (
                                spinner
                            ) : (
                                <FileDownloadIcon fontSize="small" />
                            )}
                        </IconButton>
                    </span>
                </Tooltip>
            ) : (
                <Button
                    data-test="download-menu-button"
                    variant="outlined"
                    color="primary"
                    disabled={disabled || isDownloading}
                    onClick={event => setAnchor(event.currentTarget)}
                    aria-haspopup="menu"
                    aria-expanded={Boolean(anchor)}
                    startIcon={isDownloading ? spinner : <FileDownloadIcon />}
                    endIcon={<ArrowDropDownIcon />}
                >
                    {formatMessage(MESSAGES.download)}
                </Button>
            )}
            <Menu
                anchorEl={anchor}
                open={Boolean(anchor)}
                onClose={closeMenus}
                anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
                transformOrigin={{ vertical: 'top', horizontal: 'right' }}
            >
                {options.map(option => renderOption(option))}
            </Menu>
            {/* opens on the left: the button is usually aligned on the right of the page */}
            <Menu
                anchorEl={subMenu?.anchor}
                open={Boolean(subMenu)}
                onClose={() => setSubMenu(null)}
                anchorOrigin={{ vertical: 'top', horizontal: 'left' }}
                transformOrigin={{ vertical: 'top', horizontal: 'right' }}
            >
                {subMenu?.options.map(option => renderOption(option, true))}
            </Menu>
        </Box>
    );
};

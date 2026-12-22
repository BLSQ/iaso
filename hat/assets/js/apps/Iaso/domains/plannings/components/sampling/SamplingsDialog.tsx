import React, { FC, useCallback, useEffect, useMemo, useState } from 'react';
import AddIcon from '@mui/icons-material/Add';
import Alert from '@mui/material/Alert/Alert';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import Dialog from '@mui/material/Dialog/Dialog';
import DialogActions from '@mui/material/DialogActions/DialogActions';
import DialogContent from '@mui/material/DialogContent/DialogContent';
import DialogTitle from '@mui/material/DialogTitle/DialogTitle';
import Radio from '@mui/material/Radio/Radio';
import Stack from '@mui/material/Stack/Stack';
import Table from '@mui/material/Table/Table';
import TableBody from '@mui/material/TableBody/TableBody';
import TableCell from '@mui/material/TableCell/TableCell';
import TableHead from '@mui/material/TableHead/TableHead';
import TablePagination from '@mui/material/TablePagination/TablePagination';
import TableRow from '@mui/material/TableRow/TableRow';
import Tooltip from '@mui/material/Tooltip/Tooltip';
import Typography from '@mui/material/Typography/Typography';
import {
    formatThousand,
    LoadingSpinner,
    textPlaceholder,
    useSafeIntl,
} from 'bluesquare-components';
import { DateTimeCell } from 'Iaso/components/Cells/DateTimeCell';
import { EllipsisText } from 'Iaso/components/EllipsisText';
import { SxStyles } from 'Iaso/types/general';
import {
    tableDefaults,
    useGetPlanningSamplings,
} from '../../hooks/requests/useGetPlanningSamplingResults';
import MESSAGES from '../../messages';
import { Planning, SamplingResult } from '../../types';
import { LevelOrgUnitType } from '../orgUnitLevels/types';
import { ViewSamplingResultDialog } from './SamplingResultDialog';
import { SamplingStatusChip } from './SamplingStatusChip';
import {
    formatMismatch,
    getSampledTypeNames,
    getSamplingMismatch,
    getSamplingStatus,
    LaunchSamplingBlocker,
} from './utils';

const styles = {
    intro: {
        mb: 2,
    },
    newSamplingButton: {
        flexShrink: 0,
        whiteSpace: 'nowrap',
    },
    table: {
        tableLayout: 'fixed',
        '& td, & th': { px: 1 },
    },
    radioColumn: { width: 48 },
    idColumn: { width: 64 },
    createdColumn: { width: 150 },
    statusColumn: { width: 110 },
    orgUnitsColumn: { width: 90 },
    infoColumn: { width: 56 },
    disabledRow: { color: 'text.disabled' },
    alert: { mt: 2 },
} satisfies SxStyles;

const LAUNCH_BLOCKER_MESSAGES = {
    published: MESSAGES.planningAlreadyPublished,
    started: MESSAGES.planningAlreadyStarted,
};

const formatOrgUnitCount = (count?: number): string =>
    count === undefined || count === null
        ? textPlaceholder
        : formatThousand(count);

type Props = {
    isOpen: boolean;
    onClose: () => void;
    onUse: (sampling: SamplingResult) => void;
    onNewSampling: () => void;
    launchBlocker?: LaunchSamplingBlocker;
    planning: Planning;
    usedSamplingId?: number | null;
    levelsCount: number;
    types: LevelOrgUnitType[];
    disabled?: boolean;
};

export const SamplingsDialog: FC<Props> = ({
    isOpen,
    onClose,
    onUse,
    onNewSampling,
    launchBlocker,
    planning,
    usedSamplingId,
    levelsCount,
    types,
    disabled = false,
}) => {
    const { formatMessage } = useSafeIntl();
    const [page, setPage] = useState(1);
    const [selectedSampling, setSelectedSampling] = useState<
        SamplingResult | undefined
    >();
    const { data, isFetching } = useGetPlanningSamplings(
        planning.id,
        page,
        isOpen,
    );
    const samplings = useMemo(() => data?.results ?? [], [data]);

    useEffect(() => {
        if (!isOpen) {
            setSelectedSampling(undefined);
            return;
        }
        setSelectedSampling(
            previous =>
                previous ??
                samplings.find(sampling => sampling.id === usedSamplingId),
        );
    }, [isOpen, samplings, usedSamplingId]);

    const mismatch = selectedSampling
        ? getSamplingMismatch(selectedSampling, levelsCount, types)
        : undefined;
    const canUse =
        !disabled &&
        Boolean(selectedSampling) &&
        !mismatch &&
        selectedSampling?.id !== usedSamplingId;

    const handlePageChange = useCallback(
        (_event: unknown, newPage: number) => setPage(newPage + 1),
        [],
    );
    const handleUse = useCallback(() => {
        if (selectedSampling) onUse(selectedSampling);
    }, [onUse, selectedSampling]);

    return (
        <Dialog fullWidth maxWidth="md" open={isOpen} onClose={onClose}>
            <DialogTitle>{formatMessage(MESSAGES.samplings)}</DialogTitle>
            <DialogContent>
                <Stack
                    direction="row"
                    alignItems="center"
                    gap={2}
                    sx={styles.intro}
                >
                    <Typography variant="body2" color="text.secondary">
                        {formatMessage(MESSAGES.samplingsDialogInfos)}
                    </Typography>
                    <Tooltip
                        title={
                            launchBlocker
                                ? formatMessage(
                                      LAUNCH_BLOCKER_MESSAGES[launchBlocker],
                                  )
                                : undefined
                        }
                    >
                        <Box component="span" sx={styles.newSamplingButton}>
                            <Button
                                variant="outlined"
                                size="small"
                                startIcon={<AddIcon />}
                                onClick={onNewSampling}
                                disabled={disabled || Boolean(launchBlocker)}
                            >
                                {formatMessage(MESSAGES.newSampling)}
                            </Button>
                        </Box>
                    </Tooltip>
                </Stack>
                {isFetching && !data && <LoadingSpinner absolute />}
                <Table size="small" sx={styles.table}>
                    <TableHead>
                        <TableRow>
                            <TableCell sx={styles.radioColumn} />
                            <TableCell sx={styles.idColumn}>Id</TableCell>
                            <TableCell sx={styles.createdColumn}>
                                {formatMessage(MESSAGES.created_at)}
                            </TableCell>
                            <TableCell>
                                {formatMessage(MESSAGES.pipeline)}
                            </TableCell>
                            <TableCell>
                                {formatMessage(MESSAGES.samplingLevels)}
                            </TableCell>
                            <TableCell sx={styles.statusColumn}>
                                {formatMessage(MESSAGES.status)}
                            </TableCell>
                            <TableCell align="right" sx={styles.orgUnitsColumn}>
                                {formatMessage(MESSAGES.orgUnits)}
                            </TableCell>
                            <TableCell sx={styles.infoColumn} />
                        </TableRow>
                    </TableHead>
                    <TableBody>
                        {samplings.length === 0 && !isFetching && (
                            <TableRow>
                                <TableCell colSpan={8}>
                                    <Typography color="text.secondary">
                                        {formatMessage(MESSAGES.noSamplings)}
                                    </Typography>
                                </TableCell>
                            </TableRow>
                        )}
                        {samplings.map(sampling => {
                            const status = getSamplingStatus(sampling);
                            const isSelectable = status === 'succeeded';
                            const typeNames = getSampledTypeNames(
                                sampling,
                                types,
                            );
                            return (
                                <TableRow
                                    key={sampling.id}
                                    hover={isSelectable}
                                    selected={
                                        sampling.id === selectedSampling?.id
                                    }
                                    sx={
                                        isSelectable
                                            ? undefined
                                            : styles.disabledRow
                                    }
                                >
                                    <TableCell>
                                        <Radio
                                            size="small"
                                            checked={
                                                sampling.id ===
                                                selectedSampling?.id
                                            }
                                            disabled={!isSelectable}
                                            onChange={() =>
                                                setSelectedSampling(sampling)
                                            }
                                        />
                                    </TableCell>
                                    <TableCell>
                                        <EllipsisText text={`${sampling.id}`} />
                                    </TableCell>
                                    <TableCell>
                                        <EllipsisText
                                            text={DateTimeCell({
                                                value: sampling.created_at,
                                            })}
                                        />
                                    </TableCell>
                                    <TableCell>
                                        <EllipsisText
                                            text={
                                                sampling.pipeline_name ||
                                                textPlaceholder
                                            }
                                        />
                                    </TableCell>
                                    <TableCell>
                                        <EllipsisText
                                            text={
                                                typeNames?.join(' › ') ??
                                                textPlaceholder
                                            }
                                        />
                                    </TableCell>
                                    <TableCell>
                                        <SamplingStatusChip status={status} />
                                    </TableCell>
                                    <TableCell align="right">
                                        <EllipsisText
                                            text={formatOrgUnitCount(
                                                sampling.group_details
                                                    ?.org_unit_count,
                                            )}
                                        />
                                    </TableCell>
                                    <TableCell align="right">
                                        <ViewSamplingResultDialog
                                            iconProps={{}}
                                            planning={planning}
                                            samplingResult={sampling}
                                        />
                                    </TableCell>
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
                {(data?.count ?? 0) > tableDefaults.limit && (
                    <TablePagination
                        component="div"
                        count={data?.count ?? 0}
                        page={page - 1}
                        rowsPerPage={tableDefaults.limit}
                        rowsPerPageOptions={[]}
                        onPageChange={handlePageChange}
                    />
                )}
                <Typography variant="caption" color="text.secondary">
                    {formatMessage(MESSAGES.onlySucceededSamplingsCanBeUsed)}
                </Typography>
                {mismatch && selectedSampling && (
                    <Alert severity="error" sx={styles.alert}>
                        {formatMismatch(
                            formatMessage,
                            selectedSampling.id,
                            mismatch,
                        )}
                    </Alert>
                )}
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>
                    {formatMessage(MESSAGES.cancel)}
                </Button>
                <Button
                    variant="contained"
                    onClick={handleUse}
                    disabled={!canUse}
                >
                    {formatMessage(MESSAGES.useThisSampling)}
                </Button>
            </DialogActions>
        </Dialog>
    );
};

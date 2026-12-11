import React, { FunctionComponent, useMemo } from 'react';
import Box from '@mui/material/Box/Box';
import Tooltip from '@mui/material/Tooltip';
import { ExcellSvg, useSafeIntl } from 'bluesquare-components';
import {
    DownloadMenuButton,
    DownloadOption,
} from 'Iaso/components/DownloadMenuButton';
import MESSAGES from './../messages';
import { exportUrl } from './../requests';
import { ExportKind, Filters } from './../types';
import { SingleExportButton } from './SingleExportButton';

type Props = {
    kinds: ExportKind[];
    filters: Filters;
    disabled?: boolean;
    requirePeriod?: boolean;
};

const LABELS: Record<ExportKind, { id: string; defaultMessage: string }> = {
    eligible: MESSAGES.eligibleBeneficiaries,
    raw: MESSAGES.rawData,
    coda: MESSAGES.register,
};

export const Exports: FunctionComponent<Props> = ({
    kinds,
    filters,
    disabled = false,
    requirePeriod = false,
}) => {
    const { formatMessage } = useSafeIntl();
    const missingPeriod =
        requirePeriod &&
        !(filters.visit_date_after && filters.visit_date_before);
    const options: DownloadOption[] = useMemo(
        () =>
            kinds.map(kind => ({
                key: kind,
                extension: 'xlsx',
                label: formatMessage(LABELS[kind]),
                url: exportUrl(kind, filters),
                icon: <ExcellSvg />,
            })),
        [kinds, filters, formatMessage],
    );
    return (
        <Box display="flex" justifyContent="flex-end" mt={2}>
            <Tooltip
                title={
                    missingPeriod ? formatMessage(MESSAGES.periodRequired) : ''
                }
                arrow
            >
                <span>
                    {options.length === 1 ? (
                        <SingleExportButton
                            option={options[0]}
                            disabled={disabled || missingPeriod}
                        />
                    ) : (
                        <DownloadMenuButton
                            options={options}
                            disabled={disabled || missingPeriod}
                        />
                    )}
                </span>
            </Tooltip>
        </Box>
    );
};

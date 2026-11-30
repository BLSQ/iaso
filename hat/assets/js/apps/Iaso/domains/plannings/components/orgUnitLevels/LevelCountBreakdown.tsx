import React, { FC } from 'react';
import AccountTreeOutlinedIcon from '@mui/icons-material/AccountTreeOutlined';
import CategoryOutlinedIcon from '@mui/icons-material/CategoryOutlined';
import DoneAllIcon from '@mui/icons-material/DoneAll';
import FilterAltOutlinedIcon from '@mui/icons-material/FilterAltOutlined';
import Box from '@mui/material/Box/Box';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import { SxStyles } from 'Iaso/types/general';
import MESSAGES from '../../messages';
import { LevelOrgUnitCounts, LevelOrgUnitType } from './types';

const styles = {
    header: {
        display: 'block',
        mb: 0.5,
        fontWeight: 'medium',
    },
    step: {
        display: 'grid',
        gridTemplateColumns: '14px minmax(0, 1fr) auto',
        gap: 0.75,
        alignItems: 'center',
        py: 0.25,
    },
    total: {
        mt: 0.25,
        pt: 0.5,
        borderTop: 1,
        borderColor: 'grey.600',
        fontWeight: 'medium',
    },
    // Tooltips have a dark background, error.main lacks contrast on it.
    empty: {
        color: 'error.light',
    },
    icon: {
        fontSize: 14,
        opacity: 0.7,
    },
    value: {
        textAlign: 'right',
    },
} satisfies SxStyles;

type Step = {
    Icon: typeof DoneAllIcon;
    label: string;
    value: string;
    isEmpty?: boolean;
    isTotal?: boolean;
};

type Props = {
    levelNumber: number;
    selectedTypes: LevelOrgUnitType[];
    counts: LevelOrgUnitCounts;
    treeCount?: number;
    hasGroups: boolean;
    rootOrgUnitName: string;
};

export const LevelCountBreakdown: FC<Props> = ({
    levelNumber,
    selectedTypes,
    counts,
    treeCount,
    hasGroups,
    rootOrgUnitName,
}) => {
    const total = treeCount ?? counts.total;
    // Can be negative for a moment, while one of the counts is refetched.
    const outsideLevelAboveCount = counts.total - total;
    const { formatMessage } = useSafeIntl();
    const steps: Step[] = selectedTypes.map(type => {
        const count = counts.countByTypeId.get(type.id) ?? 0;
        return {
            Icon: CategoryOutlinedIcon,
            label: formatMessage(MESSAGES.typeUnderOrgUnit, {
                type: type.name,
                orgUnit: rootOrgUnitName,
            }),
            value: `${count}`,
            isEmpty: count === 0,
        };
    });
    if (hasGroups) {
        steps.push({
            Icon: FilterAltOutlinedIcon,
            label: formatMessage(MESSAGES.notInSelectedGroups),
            value: `−${counts.typesTotal - counts.total}`,
        });
    }
    if (outsideLevelAboveCount > 0) {
        steps.push({
            Icon: AccountTreeOutlinedIcon,
            label: formatMessage(
                MESSAGES.outsideLevelAbove,
                numericValues({ number: levelNumber - 1 }),
            ),
            value: `−${outsideLevelAboveCount}`,
        });
    }
    steps.push({
        Icon: DoneAllIcon,
        label: formatMessage(
            MESSAGES.assignableAtLevel,
            numericValues({ number: levelNumber }),
        ),
        value: `${total}`,
        isEmpty: total === 0,
        isTotal: true,
    });

    return (
        <Box>
            <Typography variant="caption" sx={styles.header}>
                {formatMessage(
                    MESSAGES.howCountIsComputed,
                    numericValues({ count: total }),
                )}
            </Typography>
            {React.Children.toArray(
                steps.map(({ Icon, label, value, isEmpty, isTotal }) => (
                    <Typography
                        variant="caption"
                        component="div"
                        sx={[
                            styles.step,
                            Boolean(isTotal) && styles.total,
                            Boolean(isEmpty) && styles.empty,
                        ]}
                    >
                        <Icon sx={styles.icon} />
                        <span>{label}</span>
                        <Box component="span" sx={styles.value}>
                            {value}
                        </Box>
                    </Typography>
                )),
            )}
        </Box>
    );
};

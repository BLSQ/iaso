import React, { FC, useCallback, useMemo, useState } from 'react';
import CircularProgress from '@mui/material/CircularProgress/CircularProgress';
import Stack from '@mui/material/Stack/Stack';
import TableBody from '@mui/material/TableBody/TableBody';
import TableCell from '@mui/material/TableCell/TableCell';
import TableRow from '@mui/material/TableRow/TableRow';
import Tooltip from '@mui/material/Tooltip/Tooltip';
import Typography from '@mui/material/Typography/Typography';
import { useSafeIntl } from 'bluesquare-components';
import InputComponent from 'Iaso/components/forms/InputComponent';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import { useGetGroupDropdown } from 'Iaso/domains/orgUnits/hooks/requests/useGetGroups';
import { SxStyles } from 'Iaso/types/general';
import { commaSeparatedIdsToArray } from 'Iaso/utils/forms';
import MESSAGES from '../../messages';
import { LevelCountBreakdown } from './LevelCountBreakdown';
import { LevelIssues } from './LevelIssues';
import { LevelMembersChips } from './LevelMembersChips';
import {
    LevelMembers,
    LevelOrgUnitType,
    LevelTypeError,
    PlanningLevel,
} from './types';
import { useGetLevelOrgUnitCounts } from './useGetLevelOrgUnitCounts';
import { EMPTY_LEVEL, getGroupIds, getLevelIssues } from './utils';

const styles = {
    row: {
        '& > td': { verticalAlign: 'top' },
    },
    rowWithDetails: {
        '& > td': { borderBottom: 'none' },
    },
    detailsCell: {
        pt: 0,
    },
    count: {
        fontWeight: 'bold',
    },
    emptyCount: {
        color: 'error.main',
    },
    countTrigger: {
        display: 'inline-flex',
        cursor: 'help',
        mt: 2,
    },
    countTooltip: {
        maxWidth: 360,
    },
} satisfies SxStyles;

type Props = {
    index: number;
    level: PlanningLevel;
    members: LevelMembers;
    isDeepest: boolean;
    typeOptions: LevelOrgUnitType[];
    typeError?: LevelTypeError;
    sourceVersionId?: number;
    rootOrgUnitId?: number;
    rootOrgUnitName: string;
    levelAbove?: PlanningLevel;
    // Counted under the org units of the level above, instead of under the root org unit.
    isTreeCounted: boolean;
    treeCount?: number;
    levelAboveTreeCount?: number;
    onChange: (index: number, changes: Partial<PlanningLevel>) => void;
    disabled?: boolean;
};

export const LevelRow: FC<Props> = ({
    index,
    level,
    members,
    isDeepest,
    typeOptions,
    typeError,
    sourceVersionId,
    rootOrgUnitId,
    rootOrgUnitName,
    levelAbove,
    isTreeCounted,
    treeCount,
    levelAboveTreeCount,
    onChange,
    disabled = false,
}) => {
    const { formatMessage } = useSafeIntl();
    const hasTypes = level.orgUnitTypeIds.length > 0;
    const isLevelAboveMissingTypes =
        index > 0 && !levelAbove?.orgUnitTypeIds.length;
    const hasGroups = level.groups.length > 0;
    // The tree count alone is enough for a single type without groups,
    // its breakdown is only fetched when the tooltip opens.
    const needsCounts =
        !isTreeCounted || level.orgUnitTypeIds.length > 1 || hasGroups;
    const [isBreakdownRequested, setIsBreakdownRequested] = useState(false);
    const handleCountTooltipOpen = useCallback(
        () => setIsBreakdownRequested(true),
        [],
    );
    const { data: counts } = useGetLevelOrgUnitCounts({
        rootOrgUnitId,
        level,
        enabled: needsCounts || isBreakdownRequested,
    });

    // Same query as the row above, served from the cache.
    const { data: levelAboveCounts } = useGetLevelOrgUnitCounts({
        rootOrgUnitId,
        level: levelAbove ?? EMPTY_LEVEL,
        enabled: !isTreeCounted,
    });
    const levelCounts = hasTypes ? counts : undefined;
    const issueCounts = needsCounts ? levelCounts : undefined;
    const total = isTreeCounted ? treeCount : levelCounts?.total;
    const levelAboveCount = isTreeCounted
        ? levelAboveTreeCount
        : levelAboveCounts?.total;
    const selectedTypes = useMemo(
        () =>
            typeOptions.filter(type => level.orgUnitTypeIds.includes(type.id)),
        [typeOptions, level.orgUnitTypeIds],
    );
    const issues = useMemo(
        () =>
            hasTypes && total !== undefined && (!needsCounts || issueCounts)
                ? getLevelIssues({
                      selectedTypes,
                      counts: issueCounts,
                      total,
                      hasGroups,
                      isFirstLevel: index === 0,
                      levelAboveCount,
                  })
                : [],
        [
            hasTypes,
            total,
            needsCounts,
            issueCounts,
            selectedTypes,
            hasGroups,
            index,
            levelAboveCount,
        ],
    );
    const hasDetails = issues.length > 0;
    const { data: levelGroupOptions } = useGetGroupDropdown(
        {
            sourceVersionId,
            orgUnitTypeIds: level.orgUnitTypeIds.join(','),
            orgUnitParentId: rootOrgUnitId,
        },
        hasTypes && Boolean(sourceVersionId),
    );

    // A group holding none of this level's org unit types belongs to another level.
    // It is no longer offered, but stays listed so it can be seen and removed.
    const misalignedGroups = useMemo(
        () =>
            level.groups.filter(
                group => counts?.countByGroupId.get(group.id) === 0,
            ),
        [level.groups, counts],
    );
    const misalignedGroupNames = misalignedGroups.map(group => group.name);
    const groupOptions = useMemo(
        () => [
            ...(levelGroupOptions ?? []),
            ...misalignedGroups.map(group => ({
                value: group.id,
                label: group.name,
            })),
        ],
        [levelGroupOptions, misalignedGroups],
    );

    const handleTypesChange = useCallback(
        (_key: string, value: string) =>
            onChange(index, {
                orgUnitTypeIds: commaSeparatedIdsToArray(value),
            }),
        [index, onChange],
    );
    const handleGroupsChange = useCallback(
        (_key: string, value: string) => {
            const selectedIds = commaSeparatedIdsToArray(value);
            const groups = groupOptions
                .filter(option => selectedIds.includes(option.value))
                .map(option => ({ id: option.value, name: option.label }));
            onChange(index, { groups });
        },
        [groupOptions, index, onChange],
    );

    return (
        <TableBody>
            <TableRow sx={[styles.row, hasDetails && styles.rowWithDetails]}>
                <TableCell>
                    <Typography fontWeight="bold">
                        {formatMessage(
                            MESSAGES.levelNumber,
                            numericValues({ number: index + 1 }),
                        )}
                    </Typography>
                    {isDeepest && (
                        <Typography variant="caption" color="text.secondary">
                            {formatMessage(MESSAGES.deepestLevel)}
                        </Typography>
                    )}
                </TableCell>
                <TableCell>
                    <LevelMembersChips members={members} />
                </TableCell>
                <TableCell>
                    <InputComponent
                        type="select"
                        multi
                        keyValue={`level-${index}-orgUnitTypes`}
                        value={level.orgUnitTypeIds}
                        onChange={handleTypesChange}
                        options={typeOptions.map(type => ({
                            value: type.id,
                            label: type.name,
                        }))}
                        label={MESSAGES.orgUnitTypes}
                        disabled={
                            disabled || (isLevelAboveMissingTypes && !hasTypes)
                        }
                        helperText={
                            isLevelAboveMissingTypes
                                ? formatMessage(
                                      MESSAGES.selectLevelAboveTypesFirst,
                                  )
                                : undefined
                        }
                        errors={
                            typeError
                                ? [formatMessage(MESSAGES[typeError])]
                                : []
                        }
                        required
                        withMarginTop={false}
                    />
                </TableCell>
                <TableCell>
                    <InputComponent
                        type="select"
                        multi
                        keyValue={`level-${index}-groups`}
                        value={getGroupIds(level)}
                        onChange={handleGroupsChange}
                        options={groupOptions}
                        disabled={disabled || !hasTypes}
                        label={MESSAGES.orgUnitGroups}
                        placeholder={formatMessage(MESSAGES.allOrgUnits)}
                        errors={
                            misalignedGroupNames.length > 0
                                ? [
                                      formatMessage(
                                          MESSAGES.groupsWithoutLevelOrgUnits,
                                          {
                                              groups: misalignedGroupNames.join(
                                                  ', ',
                                              ),
                                          },
                                      ),
                                  ]
                                : []
                        }
                        withMarginTop={false}
                    />
                </TableCell>
                <TableCell align="right">
                    {hasTypes && total !== undefined ? (
                        <Tooltip
                            slotProps={{ tooltip: { sx: styles.countTooltip } }}
                            onOpen={handleCountTooltipOpen}
                            title={
                                levelCounts ? (
                                    <LevelCountBreakdown
                                        levelNumber={index + 1}
                                        selectedTypes={selectedTypes}
                                        counts={levelCounts}
                                        treeCount={treeCount}
                                        hasGroups={hasGroups}
                                        rootOrgUnitName={rootOrgUnitName}
                                    />
                                ) : (
                                    <CircularProgress
                                        size={16}
                                        color="inherit"
                                    />
                                )
                            }
                        >
                            <Stack
                                alignItems="baseline"
                                direction="row"
                                sx={styles.countTrigger}
                            >
                                <Typography
                                    sx={[
                                        styles.count,
                                        total === 0 && styles.emptyCount,
                                    ]}
                                >
                                    {total}
                                </Typography>
                                {hasGroups && levelCounts && (
                                    <Typography
                                        variant="caption"
                                        color="text.secondary"
                                    >
                                        /{levelCounts.typesTotal}
                                    </Typography>
                                )}
                            </Stack>
                        </Tooltip>
                    ) : null}
                </TableCell>
            </TableRow>
            {hasDetails && (
                <TableRow>
                    <TableCell />
                    <TableCell colSpan={4} sx={styles.detailsCell}>
                        <LevelIssues
                            issues={issues}
                            rootOrgUnitName={rootOrgUnitName}
                        />
                    </TableCell>
                </TableRow>
            )}
        </TableBody>
    );
};

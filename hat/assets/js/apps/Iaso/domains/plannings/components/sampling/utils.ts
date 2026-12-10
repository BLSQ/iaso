import moment from 'moment';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import { FormatMessage } from 'Iaso/types/general';
import MESSAGES from '../../messages';
import { Planning, SamplingResult } from '../../types';
import {
    LevelGroup,
    LevelOrgUnitType,
    PlanningLevel,
} from '../orgUnitLevels/types';
import { EMPTY_LEVEL } from '../orgUnitLevels/utils';
import { Criteria, TaskStatus } from './types';

export type SamplingStatus = 'succeeded' | 'running' | 'failed';

const RUNNING_STATUSES: TaskStatus[] = ['QUEUED', 'RUNNING'];
const SUCCEEDED_STATUSES: TaskStatus[] = ['SUCCESS', 'EXPORTED'];

export const getSamplingStatus = (sampling: SamplingResult): SamplingStatus => {
    const status = sampling.task_details?.status;
    if (status && RUNNING_STATUSES.includes(status)) return 'running';
    if (status && SUCCEEDED_STATUSES.includes(status) && sampling.group_id) {
        return 'succeeded';
    }
    return 'failed';
};

export const getSampledTypeIds = (
    sampling: SamplingResult,
): number[] | undefined => {
    const typeIds = sampling.parameters?.org_unit_type_sequence_identifiers;
    return Array.isArray(typeIds) ? typeIds.map(Number) : undefined;
};

export type SamplingMismatch =
    | { type: 'unknownLevels' }
    | { type: 'levelsCount'; sampledCount: number; planningCount: number }
    | { type: 'levelDepth'; levelNumber: number; typeName: string };

// Planning level N sits at depth N below the root org unit.
export const getSamplingMismatch = (
    sampling: SamplingResult,
    planningLevelsCount: number,
    types: LevelOrgUnitType[],
): SamplingMismatch | undefined => {
    const sampledTypeIds = getSampledTypeIds(sampling);
    if (!sampledTypeIds?.length) return { type: 'unknownLevels' };
    if (sampledTypeIds.length !== planningLevelsCount) {
        return {
            type: 'levelsCount',
            sampledCount: sampledTypeIds.length,
            planningCount: planningLevelsCount,
        };
    }
    const typeById = new Map(types.map(type => [type.id, type]));
    const misplacedIndex = sampledTypeIds.findIndex(
        (typeId, index) => typeById.get(typeId)?.depth !== index + 1,
    );
    if (misplacedIndex === -1) return undefined;
    const typeId = sampledTypeIds[misplacedIndex];
    return {
        type: 'levelDepth',
        levelNumber: misplacedIndex + 1,
        typeName: typeById.get(typeId)?.name ?? `${typeId}`,
    };
};

export const formatMismatch = (
    formatMessage: FormatMessage,
    samplingId: number,
    mismatch: SamplingMismatch,
): string => {
    switch (mismatch.type) {
        case 'unknownLevels':
            return formatMessage(MESSAGES.samplingUnknownLevels, {
                id: `${samplingId}`,
            });
        case 'levelsCount':
            return formatMessage(MESSAGES.samplingLevelsCountMismatch, {
                id: `${samplingId}`,
                ...numericValues({
                    sampledCount: mismatch.sampledCount,
                    planningCount: mismatch.planningCount,
                }),
            });
        case 'levelDepth':
            return formatMessage(MESSAGES.samplingLevelDepthMismatch, {
                id: `${samplingId}`,
                typeName: mismatch.typeName,
                ...numericValues({ levelNumber: mismatch.levelNumber }),
            });
        default:
            return '';
    }
};

export const getSampledTypeNames = (
    sampling: SamplingResult,
    types: LevelOrgUnitType[],
): string[] | undefined => {
    const typeNameById = new Map(types.map(type => [type.id, type.name]));
    return getSampledTypeIds(sampling)?.map(
        typeId => typeNameById.get(typeId) ?? `${typeId}`,
    );
};

// A sampling has a single group, used on every planning level.
export const applySamplingGroupToLevels = (
    levels: PlanningLevel[],
    levelsCount: number,
    samplingGroup: LevelGroup,
    previousSamplingGroupId?: number,
): PlanningLevel[] =>
    Array.from({ length: levelsCount }, (_, index) => {
        const level = levels[index] ?? EMPTY_LEVEL;
        const otherGroups = level.groups.filter(
            group =>
                group.id !== samplingGroup.id &&
                group.id !== previousSamplingGroupId,
        );
        return { ...level, groups: [...otherGroups, samplingGroup] };
    });

export const removeSamplingGroupFromLevels = (
    levels: PlanningLevel[],
    samplingGroupId: number,
): PlanningLevel[] =>
    levels.map(level => ({
        ...level,
        groups: level.groups.filter(group => group.id !== samplingGroupId),
    }));

export const canLaunchSampling = (planning: Planning): boolean => {
    const isPublished = Boolean(planning.published_at);
    const hasStarted = Boolean(
        planning.started_at &&
        moment().isAfter(moment(planning.started_at), 'day'),
    );
    return !isPublished && !hasStarted;
};

export const getPlanningLevelTypes = (
    levels: PlanningLevel[],
    levelsCount: number,
    types: LevelOrgUnitType[],
): LevelOrgUnitType[][] =>
    Array.from({ length: levelsCount }, (_, index) => {
        const typeIds = levels[index]?.orgUnitTypeIds ?? [];
        return types.filter(type => typeIds.includes(type.id));
    });

const DEFAULT_CRITERIA: Criteria = 'RURAL/URBAN';

// A planning level with several types samples its first one until the user picks another.
export const getDefaultLqasParameters = (levelTypes: LevelOrgUnitType[][]) => ({
    org_unit_type_sequence_identifiers: levelTypes.map(types => types[0]?.id),
    org_unit_type_quantities: levelTypes.map(() => undefined),
    org_unit_type_exceptions: levelTypes.map(() => ''),
    org_unit_type_criteria: levelTypes.map(() => DEFAULT_CRITERIA),
});

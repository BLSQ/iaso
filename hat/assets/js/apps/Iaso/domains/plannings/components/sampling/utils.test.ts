import moment from 'moment';
import { describe, expect, it } from 'vitest';
import { SamplingResult } from '../../types';
import { LevelOrgUnitType, PlanningLevel } from '../orgUnitLevels/types';
import { TaskStatus } from './types';
import {
    applySamplingGroupToLevels,
    getDefaultLqasParameters,
    getLaunchSamplingBlocker,
    getPlanningLevelTypes,
    getSampledTypeNames,
    getSamplingMismatch,
    getSamplingStatus,
    removeSamplingGroupFromLevels,
} from './utils';

const makeSampling = ({
    status = 'SUCCESS',
    groupId = 10,
    typeIds,
}: {
    status?: TaskStatus;
    groupId?: number;
    typeIds?: number[];
} = {}): SamplingResult => ({
    id: 1,
    planning: 1,
    task_id: 1,
    task_details: { id: 1, name: 'task', status },
    pipeline_id: 'pipeline',
    pipeline_version: '1',
    pipeline_name: 'LQAS',
    group_id: groupId,
    parameters: typeIds ? { org_unit_type_sequence_identifiers: typeIds } : {},
    created_at: 0,
    created_by: 1,
    created_by_details: { id: 1, username: 'user' },
});

const TYPES: LevelOrgUnitType[] = [
    { id: 1, name: 'District', depth: 1 },
    { id: 2, name: 'Area', depth: 2 },
    { id: 3, name: 'Health center', depth: 3 },
];

describe('getSamplingStatus', () => {
    it('is succeeded when the task succeeded and the sampling has a group', () => {
        expect(getSamplingStatus(makeSampling())).toBe('succeeded');
    });

    it('is running while the task is queued or running', () => {
        expect(getSamplingStatus(makeSampling({ status: 'QUEUED' }))).toBe(
            'running',
        );
        expect(getSamplingStatus(makeSampling({ status: 'RUNNING' }))).toBe(
            'running',
        );
    });

    it('is failed when the task errored or the succeeded sampling has no group', () => {
        expect(getSamplingStatus(makeSampling({ status: 'ERRORED' }))).toBe(
            'failed',
        );
        expect(getSamplingStatus(makeSampling({ groupId: 0 }))).toBe('failed');
    });
});

describe('getSamplingMismatch', () => {
    it('has no mismatch when each sampled type sits at its planning level depth', () => {
        const sampling = makeSampling({ typeIds: [1, 2, 3] });
        expect(getSamplingMismatch(sampling, 3, TYPES)).toBeUndefined();
    });

    it('reports unknown levels when the parameters have no type sequence', () => {
        expect(getSamplingMismatch(makeSampling(), 3, TYPES)).toEqual({
            type: 'unknownLevels',
        });
    });

    it('reports a different levels count', () => {
        const sampling = makeSampling({ typeIds: [1, 2] });
        expect(getSamplingMismatch(sampling, 3, TYPES)).toEqual({
            type: 'levelsCount',
            sampledCount: 2,
            planningCount: 3,
        });
    });

    it('reports the first sampled type that skips a depth', () => {
        const sampling = makeSampling({ typeIds: [1, 3] });
        expect(getSamplingMismatch(sampling, 2, TYPES)).toEqual({
            type: 'levelDepth',
            levelNumber: 2,
            typeName: 'Health center',
        });
    });
});

describe('getSampledTypeNames', () => {
    it('names the sampled types, falling back to the id of unknown types', () => {
        const sampling = makeSampling({ typeIds: [1, 99] });
        expect(getSampledTypeNames(sampling, TYPES)).toEqual([
            'District',
            '99',
        ]);
    });
});

describe('applySamplingGroupToLevels', () => {
    const samplingGroup = { id: 10, name: 'Sampling' };

    it('adds the sampling group to every level and keeps their types and other groups', () => {
        const levels: PlanningLevel[] = [
            { orgUnitTypeIds: [1], groups: [{ id: 5, name: 'Rural' }] },
        ];
        expect(applySamplingGroupToLevels(levels, 2, samplingGroup)).toEqual([
            {
                orgUnitTypeIds: [1],
                groups: [{ id: 5, name: 'Rural' }, samplingGroup],
            },
            { orgUnitTypeIds: [], groups: [samplingGroup] },
        ]);
    });

    it('replaces the group of the previously used sampling without duplicating the new one', () => {
        const levels: PlanningLevel[] = [
            {
                orgUnitTypeIds: [1],
                groups: [{ id: 7, name: 'Old sampling' }, samplingGroup],
            },
        ];
        expect(applySamplingGroupToLevels(levels, 1, samplingGroup, 7)).toEqual(
            [{ orgUnitTypeIds: [1], groups: [samplingGroup] }],
        );
    });
});

describe('getPlanningLevelTypes', () => {
    it('lists the types of each planning level, with no type for levels not configured yet', () => {
        const levels: PlanningLevel[] = [
            { orgUnitTypeIds: [1], groups: [] },
            { orgUnitTypeIds: [2, 3], groups: [] },
        ];
        expect(getPlanningLevelTypes(levels, 3, TYPES)).toEqual([
            [TYPES[0]],
            [TYPES[1], TYPES[2]],
            [],
        ]);
    });
});

describe('getDefaultLqasParameters', () => {
    it('samples the first type of each level with the default criteria, no quantity and no exclusion', () => {
        expect(
            getDefaultLqasParameters([[TYPES[0]], [TYPES[1], TYPES[2]]]),
        ).toEqual({
            org_unit_type_sequence_identifiers: [1, 2],
            org_unit_type_quantities: [undefined, undefined],
            org_unit_type_exceptions: ['', ''],
            org_unit_type_criteria: ['RURAL/URBAN', 'RURAL/URBAN'],
        });
    });
});

describe('removeSamplingGroupFromLevels', () => {
    it('removes the sampling group from every level and keeps the other groups', () => {
        const levels: PlanningLevel[] = [
            {
                orgUnitTypeIds: [1],
                groups: [
                    { id: 5, name: 'Rural' },
                    { id: 10, name: 'Sampling' },
                ],
            },
            { orgUnitTypeIds: [2], groups: [{ id: 10, name: 'Sampling' }] },
        ];
        expect(removeSamplingGroupFromLevels(levels, 10)).toEqual([
            { orgUnitTypeIds: [1], groups: [{ id: 5, name: 'Rural' }] },
            { orgUnitTypeIds: [2], groups: [] },
        ]);
    });
});

describe('getLaunchSamplingBlocker', () => {
    const yesterday = moment().subtract(1, 'day').format('L');
    const tomorrow = moment().add(1, 'day').format('L');

    it('allows launching on a draft planning that has not started', () => {
        expect(
            getLaunchSamplingBlocker({
                publishingStatus: 'draft',
                startDate: tomorrow,
            }),
        ).toBeUndefined();
    });

    it('blocks a published planning', () => {
        expect(
            getLaunchSamplingBlocker({
                publishingStatus: 'published',
                startDate: tomorrow,
            }),
        ).toBe('published');
    });

    it('blocks a draft planning whose start date has passed, as started', () => {
        expect(
            getLaunchSamplingBlocker({
                publishingStatus: 'draft',
                startDate: yesterday,
            }),
        ).toBe('started');
    });
});

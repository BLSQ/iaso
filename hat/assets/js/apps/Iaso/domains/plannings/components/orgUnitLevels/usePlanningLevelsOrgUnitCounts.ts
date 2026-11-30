import { useMemo } from 'react';
import { UseQueryResult } from 'react-query';
import { apiMicroplanningPlanningsLevelsOrgUnitCountCreate } from 'Iaso/api/plannings/endpoints/micro-plannings/micro-plannings';
import { LevelOrgUnitCountRequest } from 'Iaso/api/plannings/models/levelOrgUnitCountRequest.zod';
import { LevelOrgUnitCountResponse } from 'Iaso/api/plannings/models/levelOrgUnitCountResponse.zod';
import { useSnackQuery } from 'Iaso/libs/apiHooks';
import { PlanningLevel } from './types';
import { getGroupIds } from './utils';

type Params = {
    planningId?: number;
    levels: PlanningLevel[];
    enabled: boolean;
};

// Levels without types are left out: the API then keeps all org units at their depth.
const toRequestBody = (levels: PlanningLevel[]): LevelOrgUnitCountRequest[] =>
    levels.flatMap((level, index) =>
        level.orgUnitTypeIds.length
            ? [
                  {
                      level: index + 1,
                      org_unit_types: level.orgUnitTypeIds,
                      org_unit_groups: getGroupIds(level),
                  },
              ]
            : [],
    );

// Levels without any org unit are missing from the response.
const toCountByLevel = (
    body: LevelOrgUnitCountRequest[],
    counts: LevelOrgUnitCountResponse[],
): Map<number, number> => {
    const countByLevel = new Map(
        counts.map(({ level, count }) => [level, count]),
    );
    return new Map(
        body.map(({ level }) => [level, countByLevel.get(level) ?? 0]),
    );
};

// Counts the org units of each level that sit under the org units of the level above,
// as the assignments tree does. Keyed by level number.
// The API counts from the saved root org unit of the planning.
export const usePlanningLevelsOrgUnitCounts = ({
    planningId,
    levels,
    enabled,
}: Params): UseQueryResult<Map<number, number>, Error> => {
    const body = useMemo(() => toRequestBody(levels), [levels]);
    return useSnackQuery({
        queryKey: ['planningLevelsOrgUnitCounts', planningId, body],
        // Mapped here rather than in `select`, so the previous data kept while refetching
        // only holds the levels it was requested for.
        queryFn: async () =>
            toCountByLevel(
                body,
                await apiMicroplanningPlanningsLevelsOrgUnitCountCreate(
                    planningId as number,
                    body,
                ),
            ),
        options: {
            enabled: enabled && Boolean(planningId) && body.length > 0,
            keepPreviousData: true,
        },
    });
};

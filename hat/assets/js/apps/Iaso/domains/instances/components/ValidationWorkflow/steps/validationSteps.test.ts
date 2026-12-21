import { describe, expect, it } from 'vitest';
import {
    Timeline,
    ValidationNodeRetrieveResponse,
} from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';
import {
    getCurrentStepOrder,
    getValidationSteps,
} from './validationStepsUtils';

const makeItem = (overrides: Partial<Timeline>): Timeline => ({
    id: 1,
    name: 'Step',
    node_template_slug: 'step',
    created_at: '2026-03-12T09:22:00Z',
    updated_at: '2026-03-12T09:22:00Z',
    type: 'TIMELINE',
    user_can_do_actions: false,
    order: 1,
    ...overrides,
});

const makeData = (timeline: Timeline[]): ValidationNodeRetrieveResponse => ({
    workflow: 'remboursement-mensuel',
    total_steps: 3,
    validation_status: 'PENDING',
    submissions: [
        {
            created_at: '2026-03-12T09:22:00Z',
            created_by: 'Jean Mbala',
            general_validation_status: 'PENDING',
            active_steps: 2,
            timeline,
        },
    ],
});

const pendingWorkflow = makeData([
    makeItem({ id: 30, order: 3, type: 'NEXT_STEP', name: 'Province' }),
    makeItem({
        id: 20,
        order: 2,
        status: 'UNKNOWN',
        user_can_do_actions: true,
        name: 'District',
    }),
    makeItem({ id: 10, order: 1, status: 'ACCEPTED', name: 'Facility' }),
]);

describe('getValidationSteps', () => {
    it('lists the steps of the latest version, last step first', () => {
        expect(
            getValidationSteps(pendingWorkflow).map(step => [
                step.item.order,
                step.state,
                step.canAct,
            ]),
        ).toEqual([
            [3, 'notStarted', false],
            [2, 'pending', true],
            [1, 'approved', false],
        ]);
    });

    it('maps rejected and skipped steps', () => {
        const data = makeData([
            makeItem({ id: 2, order: 2, status: 'REJECTED' }),
            makeItem({ id: 1, order: 1, status: 'SKIPPED' }),
        ]);
        expect(getValidationSteps(data).map(step => step.state)).toEqual([
            'rejected',
            'skipped',
        ]);
    });

    it('never shows a (re)submission marker as a pending step', () => {
        const data = makeData([
            makeItem({ id: 2, order: 2, status: 'NEW_VERSION' }),
            makeItem({ id: 1, order: 1, status: 'SUBMISSION' }),
        ]);
        expect(getValidationSteps(data).map(step => step.state)).toEqual([
            'notStarted',
            'notStarted',
        ]);
        expect(getCurrentStepOrder(getValidationSteps(data))).toBeUndefined();
    });

    it('returns no steps without validation data', () => {
        expect(getValidationSteps(undefined)).toEqual([]);
    });
});

describe('getCurrentStepOrder', () => {
    it('is the first pending step', () => {
        expect(getCurrentStepOrder(getValidationSteps(pendingWorkflow))).toBe(
            2,
        );
    });

    it('is undefined when nothing is pending', () => {
        const data = makeData([
            makeItem({ id: 1, order: 1, status: 'ACCEPTED' }),
        ]);
        expect(getCurrentStepOrder(getValidationSteps(data))).toBeUndefined();
    });
});

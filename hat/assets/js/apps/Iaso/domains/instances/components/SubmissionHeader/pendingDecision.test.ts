import moment from 'moment';
import { describe, expect, it } from 'vitest';
import {
    Timeline,
    ValidationNodeRetrieveResponse,
    ValidationNodeRetrieveResponseSubmission,
} from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';
import { getPendingDecision } from './pendingDecision';

const NOW = moment('2026-03-23T10:00:00Z');

const makeStep = (overrides: Partial<Timeline> = {}): Timeline => ({
    id: 12,
    name: 'District validation',
    node_template_slug: 'district-validation',
    created_at: '2026-03-12T09:22:00Z',
    updated_at: '2026-03-12T09:22:00Z',
    status: 'UNKNOWN',
    type: 'TIMELINE',
    user_can_do_actions: true,
    order: 2,
    ...overrides,
});

const makeSubmission = (
    overrides: Partial<ValidationNodeRetrieveResponseSubmission> = {},
): ValidationNodeRetrieveResponseSubmission => ({
    created_at: '2026-03-12T09:22:00Z',
    created_by: 'Jean Mbala',
    general_validation_status: 'PENDING',
    active_steps: 2,
    timeline: [makeStep()],
    ...overrides,
});

const makeData = (
    submissions: ValidationNodeRetrieveResponseSubmission[],
): ValidationNodeRetrieveResponse => ({
    workflow: 'remboursement-mensuel',
    total_steps: 3,
    validation_status: submissions[0]?.general_validation_status ?? 'PENDING',
    submissions,
});

describe('getPendingDecision', () => {
    it('returns the step waiting on the user', () => {
        expect(
            getPendingDecision(makeData([makeSubmission()]), 7, NOW),
        ).toEqual({
            nodeId: 12,
            stepName: 'District validation',
            order: 2,
            totalSteps: 3,
            pendingForDays: 11,
            resubmittedAfterRejection: false,
            rejectedByCurrentUser: false,
        });
    });

    it('flags a resubmission after a rejection', () => {
        const data = makeData([
            makeSubmission(),
            makeSubmission({ general_validation_status: 'REJECTED' }),
        ]);
        expect(
            getPendingDecision(data, 7, NOW)?.resubmittedAfterRejection,
        ).toBe(true);
    });

    it('tells whether the current user is the one who rejected', () => {
        const data = makeData([
            makeSubmission(),
            makeSubmission({
                general_validation_status: 'REJECTED',
                timeline: [makeStep({ status: 'REJECTED', updated_by_id: 7 })],
            }),
        ]);
        expect(getPendingDecision(data, 7, NOW)?.rejectedByCurrentUser).toBe(
            true,
        );
        expect(getPendingDecision(data, 8, NOW)?.rejectedByCurrentUser).toBe(
            false,
        );
    });

    it('returns nothing when the user cannot act on the pending step', () => {
        const data = makeData([
            makeSubmission({
                timeline: [makeStep({ user_can_do_actions: false })],
            }),
        ]);
        expect(getPendingDecision(data, 7, NOW)).toBeUndefined();
    });

    it('returns nothing when the latest version is not pending', () => {
        const data = makeData([
            makeSubmission({
                general_validation_status: 'APPROVED',
                timeline: [makeStep({ status: 'ACCEPTED' })],
            }),
        ]);
        expect(getPendingDecision(data, 7, NOW)).toBeUndefined();
    });

    it('ignores the steps that are only reachable by skipping others', () => {
        const data = makeData([
            makeSubmission({
                timeline: [
                    makeStep({ type: 'NEXT_BYPASS', status: undefined }),
                ],
            }),
        ]);
        expect(getPendingDecision(data, 7, NOW)).toBeUndefined();
    });

    it('returns nothing without validation data', () => {
        expect(getPendingDecision(undefined, 7, NOW)).toBeUndefined();
    });
});

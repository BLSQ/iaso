import moment from 'moment';
import { describe, expect, it } from 'vitest';
import {
    PERIOD_TYPE_DAY,
    PERIOD_TYPE_FINANCIAL_NOV,
    PERIOD_TYPE_MONTH,
    PERIOD_TYPE_QUARTER,
    PERIOD_TYPE_QUARTER_NOV,
    PERIOD_TYPE_WEEK,
} from '../periods/constants';
import {
    getPeriodDeadline,
    getPeriodEnd,
    getPreviousPeriods,
} from './promptnessDeadlines';

const day = (value: moment.Moment) => value.format('YYYY-MM-DD');

describe('getPeriodEnd', () => {
    it.each([
        ['202608', '2026-08-31'],
        ['202602', '2026-02-28'],
        ['2026Q1', '2026-03-31'],
        ['2026S2', '2026-12-31'],
        ['2026', '2026-12-31'],
        ['2026NovQ1', '2026-01-31'],
        ['2026NovQ4', '2026-10-31'],
        ['2026Nov', '2026-10-31'],
        ['2026W1', '2026-01-04'],
        ['20261020', '2026-10-20'],
    ])('returns the last day of %s', (period, expected) => {
        expect(day(getPeriodEnd(period))).toBe(expected);
    });
});

describe('getPreviousPeriods', () => {
    const today = moment('2026-09-15');

    it.each([
        [PERIOD_TYPE_MONTH, ['202608', '202607', '202606']],
        [PERIOD_TYPE_QUARTER, ['2026Q2', '2026Q1', '2025Q4']],
        [PERIOD_TYPE_WEEK, ['2026W37', '2026W36', '2026W35']],
        [PERIOD_TYPE_DAY, ['20260914', '20260913', '20260912']],
        [PERIOD_TYPE_FINANCIAL_NOV, ['2025Nov', '2024Nov', '2023Nov']],
        [PERIOD_TYPE_QUARTER_NOV, ['2026NovQ3', '2026NovQ2', '2026NovQ1']],
    ])(
        'returns the %s periods before the current one, the most recent first',
        (periodType, expected) => {
            expect(getPreviousPeriods(periodType, 3, today)).toEqual(expected);
        },
    );
});

describe('getPeriodDeadline', () => {
    it('is on time until the period end plus the grace days', () => {
        const deadline = getPeriodDeadline('202608', 10);
        expect(day(deadline.end)).toBe('2026-08-31');
        expect(day(deadline.onTimeUntil)).toBe('2026-09-10');
        expect(day(deadline.lateFrom)).toBe('2026-09-11');
    });

    it('is on time until the period end without grace days', () => {
        const deadline = getPeriodDeadline('202602', 0);
        expect(day(deadline.onTimeUntil)).toBe('2026-02-28');
        expect(day(deadline.lateFrom)).toBe('2026-03-01');
    });

    it('can end in the next year', () => {
        const deadline = getPeriodDeadline('202612', 10);
        expect(day(deadline.onTimeUntil)).toBe('2027-01-10');
    });
});

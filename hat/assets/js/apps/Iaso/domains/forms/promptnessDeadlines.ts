import moment, { Moment } from 'moment';
import { PERIOD_TYPE_DAY, PERIOD_TYPE_WEEK } from '../periods/constants';
import { Period } from '../periods/models';
import { getCurrentPeriodString, getISOWeekDates } from '../periods/utils';

export const DEADLINE_DATE_FORMAT = 'L';

export type PeriodDeadline = {
    period: string;
    end: Moment;
    onTimeUntil: Moment;
    lateFrom: Moment;
};

export const getPeriodEnd = (periodString: string): Moment => {
    const period = new Period(periodString);
    if (period.periodType === PERIOD_TYPE_DAY) {
        return moment([period.year, period.month - 1, period.day]);
    }
    if (period.periodType === PERIOD_TYPE_WEEK) {
        const { end } = getISOWeekDates(periodString);
        return moment([
            end.getUTCFullYear(),
            end.getUTCMonth(),
            end.getUTCDate(),
        ]);
    }

    return moment([period.year, period.month - 1, 1])
        .endOf('month')
        .startOf('day');
};

export const getPreviousPeriods = (
    periodType: string,
    count: number,
    today: Moment = moment(),
): string[] => {
    if (periodType === PERIOD_TYPE_DAY) {
        return Array.from({ length: count }, (_, index) =>
            today
                .clone()
                .subtract(index + 1, 'day')
                .format('YYYYMMDD'),
        );
    }
    const current = getCurrentPeriodString(periodType, today);
    if (!current) return [];
    return new Period(current).previousPeriods(count).reverse();
};

export const getPeriodDeadline = (
    period: string,
    gracePeriodDays: number,
): PeriodDeadline => {
    const end = getPeriodEnd(period);
    const onTimeUntil = end.clone().add(gracePeriodDays, 'days');
    return {
        period,
        end,
        onTimeUntil,
        lateFrom: onTimeUntil.clone().add(1, 'day'),
    };
};

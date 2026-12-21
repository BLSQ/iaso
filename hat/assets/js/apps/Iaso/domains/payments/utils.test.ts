import { describe, expect, it } from 'vitest';
import { isPaymentLotLocked } from './utils';

const lotWithTask = (
    status: 'QUEUED' | 'RUNNING' | 'SUCCESS' | 'ERRORED' | 'KILLED',
) => ({
    task: { id: 1, status, ended_at: '' },
});

describe('isPaymentLotLocked', () => {
    it('locks a lot while its task is queued or running', () => {
        expect(isPaymentLotLocked(lotWithTask('QUEUED'))).toBe(true);
        expect(isPaymentLotLocked(lotWithTask('RUNNING'))).toBe(true);
    });

    it('does not lock a lot whose task is finished', () => {
        expect(isPaymentLotLocked(lotWithTask('KILLED'))).toBe(false);
        expect(isPaymentLotLocked(lotWithTask('ERRORED'))).toBe(false);
        expect(isPaymentLotLocked(lotWithTask('SUCCESS'))).toBe(false);
    });

    it('does not lock a lot without task', () => {
        expect(isPaymentLotLocked({ task: undefined })).toBe(false);
    });
});

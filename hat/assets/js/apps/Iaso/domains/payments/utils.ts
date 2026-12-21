import { isTaskActive } from '../tasks/utils';
import { PaymentLot } from './types';

// A lot is locked while a task is changing its payments. A finished task left on the lot
// (e.g. killed before it started) doesn't lock it.
export const isPaymentLotLocked = (
    paymentLot: Pick<PaymentLot, 'task'>,
): boolean => Boolean(paymentLot.task && isTaskActive(paymentLot.task));

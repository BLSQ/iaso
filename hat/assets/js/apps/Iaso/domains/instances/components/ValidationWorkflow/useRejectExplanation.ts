import { useMemo } from 'react';
import { useSafeIntl } from 'bluesquare-components';
import range from 'lodash/range';
import { useLocale } from 'Iaso/domains/app/contexts/LocaleContext';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import { useGetInstance } from '../../hooks/requests/useGetInstance';
import MESSAGES from '../../messages';
import { useGetSubmissionValidationStatus } from './useGetSubmissionValidationStatus';

/** Step numbers from `from` to `to`, both included, e.g. ["2", "3", "4"] */
const stepNumbers = (from: number, to: number): string[] =>
    range(from, to + 1).map(String);

/**
 * What a rejection does: who gets the submission back, and which later steps
 * wait until it is approved again up to the rejected step.
 */
export const useRejectExplanation = (
    instanceId: number,
    stepOrder: number,
): { title: string; explanation: string } => {
    const { formatMessage } = useSafeIntl();
    const { locale } = useLocale();
    // the page loaded both already: these come from the cache
    const { data: instance } = useGetInstance(`${instanceId}`);
    const { data: validation } = useGetSubmissionValidationStatus(instanceId);
    const listFormat = useMemo(
        () => new Intl.ListFormat(locale, { type: 'conjunction' }),
        [locale],
    );

    const displayName = validation?.display_name;
    // the person's name as they would sign it, e.g. "Jean Mbala"
    const createdBy = instance?.created_by;
    const submitter =
        [createdBy?.first_name, createdBy?.last_name]
            .filter(Boolean)
            .join(' ') || createdBy?.username;
    const orgUnit = instance?.org_unit?.name;

    const sentBack =
        submitter && orgUnit
            ? formatMessage(MESSAGES.rejectSendsBackTo, {
                  order: `${stepOrder}`,
                  submitter,
                  orgUnit,
              })
            : formatMessage(MESSAGES.rejectSendsBack, {
                  order: `${stepOrder}`,
              });
    const laterSteps = stepNumbers(stepOrder + 1, validation?.total_steps ?? 0);
    const stepsAgain = stepNumbers(1, stepOrder);
    const waiting =
        laterSteps.length > 0
            ? formatMessage(MESSAGES.rejectLaterStepsWait, {
                  ...numericValues({
                      laterCount: laterSteps.length,
                      againCount: stepsAgain.length,
                  }),
                  laterSteps: listFormat.format(laterSteps),
                  stepsAgain: listFormat.format(stepsAgain),
              })
            : '';

    return {
        title: displayName
            ? formatMessage(MESSAGES.rejectSubmissionNamed, {
                  name: displayName,
              })
            : formatMessage(MESSAGES.rejectSubmission),
        explanation: [sentBack, waiting].filter(Boolean).join(' '),
    };
};

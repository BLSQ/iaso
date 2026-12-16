import { UseMutationResult } from 'react-query';
import { useSnackMutation } from '../../../libs/apiHooks';
import { createForm, updateForm } from '../requests';
import { Form, FormValues, FormWritePayload } from '../types/forms';

export const getFormWritePayload = ({
    possible_fields: _possibleFields,
    promptness_grace_period_days: promptnessGracePeriodDays,
    track_promptness: trackPromptness,
    ...values
}: FormValues): FormWritePayload => ({
    ...values,
    ...(values.period_type
        ? {
              promptness_grace_period_days: trackPromptness
                  ? promptnessGracePeriodDays
                  : null,
          }
        : {}),
});

const saveForm = (values: FormValues): Promise<Form> => {
    const payload = getFormWritePayload(values);
    return values.id ? updateForm(values.id, payload) : createForm(payload);
};

export const useSaveForm = (): UseMutationResult<Form, unknown, FormValues> =>
    useSnackMutation<Form, unknown, FormValues>({
        mutationFn: saveForm,
        invalidateQueryKey: ['forms'],
        ignoreErrorCodes: [400],
    });

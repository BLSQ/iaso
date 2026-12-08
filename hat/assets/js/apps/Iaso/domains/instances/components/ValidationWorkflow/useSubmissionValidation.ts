import { ValidationNodeRetrieveResponse } from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';
import { useValidationAvailability } from './InstanceValidationWidgetPaper';
import { useGetSubmissionValidationStatus } from './useGetSubmissionValidationStatus';

type ValidationAvailability = ReturnType<typeof useValidationAvailability>;

/**
 * Validation data of the submission, fetched only when the validation workflow
 * is available to the current user. The page header, rail and title share it
 * through the query cache.
 */
export const useSubmissionValidation = (
    instanceId?: number,
): {
    availability: ValidationAvailability;
    data?: ValidationNodeRetrieveResponse;
} => {
    const availability = useValidationAvailability();
    const { data } = useGetSubmissionValidationStatus(
        availability === 'available' ? instanceId : undefined,
    );
    return { availability, data };
};

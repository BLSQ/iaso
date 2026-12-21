import { LINKS } from '../../../utils/permissions';
import { useCurrentUser } from '../../../utils/usersUtils';
import { userHasPermission } from '../../users/utils';

// Links are readable from the org unit details page; validating one needs the links permission.
export const useCanValidateLinks = (): boolean =>
    userHasPermission(LINKS, useCurrentUser());

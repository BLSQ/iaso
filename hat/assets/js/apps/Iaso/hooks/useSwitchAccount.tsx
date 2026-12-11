import { UseMutationResult } from 'react-query';
import { AccountSwitchResponse } from '../api/accounts/models';
import { postRequest } from '../libs/Api';
import { useSnackMutation } from '../libs/apiHooks';

export const useSwitchAccount = (
    onSuccess?: (data: AccountSwitchResponse) => void,
): UseMutationResult<any> =>
    useSnackMutation({
        mutationFn: accountId =>
            postRequest('/api/accounts/switch/', { account_id: accountId }),
        options: { onSuccess: onSuccess || (() => null) },
        showSuccessSnackBar: false,
    });

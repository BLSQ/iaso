import React from 'react';
import { renderHook, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import {
    ReferenceSubmissionContent,
    useHasReferenceSubmission,
} from './ReferenceSubmission';
import { makeInstance } from './testUtils';

const { mockSaveOrgUnit, mockCurrentUser, mockCanEditOrgUnit } = vi.hoisted(
    () => ({
        mockSaveOrgUnit: vi.fn(),
        mockCurrentUser: vi.fn(),
        mockCanEditOrgUnit: vi.fn(),
    }),
);

vi.mock('Iaso/utils/usersUtils', async () => {
    const actual = await vi.importActual('Iaso/utils/usersUtils');
    return {
        ...actual,
        useCurrentUser: mockCurrentUser,
        useCheckUserHasWritePermissionOnOrgunit: mockCanEditOrgUnit,
    };
});

vi.mock('Iaso/domains/orgUnits/hooks', () => ({
    useSaveOrgUnit: () => ({ mutate: mockSaveOrgUnit, isLoading: false }),
}));

const withAccess = ({
    featureFlags = ['SHOW_LINK_INSTANCE_REFERENCE'],
    permissions = ['iaso_update_submission'],
}: { featureFlags?: string[]; permissions?: string[] } = {}) => ({
    account: { feature_flags: featureFlags },
    permissions,
});

describe('useHasReferenceSubmission', () => {
    it('applies to the submissions of a reference form with the feature flag', () => {
        mockCurrentUser.mockReturnValue(withAccess());
        const { result } = renderHook(() =>
            useHasReferenceSubmission(
                makeInstance({ is_instance_of_reference_form: true }),
            ),
        );
        expect(result.current).toBe(true);
    });

    it('does not apply without the feature flag', () => {
        mockCurrentUser.mockReturnValue(withAccess({ featureFlags: [] }));
        const { result } = renderHook(() =>
            useHasReferenceSubmission(
                makeInstance({ is_instance_of_reference_form: true }),
            ),
        );
        expect(result.current).toBe(false);
    });

    it('does not apply to the submissions of other forms', () => {
        mockCurrentUser.mockReturnValue(withAccess());
        const { result } = renderHook(() =>
            useHasReferenceSubmission(makeInstance()),
        );
        expect(result.current).toBe(false);
    });
});

describe('ReferenceSubmissionContent', () => {
    beforeEach(() => {
        mockSaveOrgUnit.mockReset();
        mockCurrentUser.mockReturnValue(withAccess());
        mockCanEditOrgUnit.mockReturnValue(true);
    });

    it('flags the submission as the reference of its org unit', async () => {
        const user = userEvent.setup();
        const instance = makeInstance({ is_instance_of_reference_form: true });
        renderWithThemeAndIntlProvider(
            <ReferenceSubmissionContent currentInstance={instance} />,
        );
        const checkbox = screen.getByRole('checkbox', {
            name: `Use as reference submission for ${instance.org_unit.name}`,
        });
        expect(checkbox).not.toBeChecked();

        await user.click(checkbox);
        // it replaces the org unit's current reference: confirmed first
        expect(mockSaveOrgUnit).not.toHaveBeenCalled();
        expect(
            screen.getByText(
                'Are you sure you want to link this submission to the orgUnit as a reference one ?',
            ),
        ).toBeInTheDocument();
        await user.click(screen.getByRole('button', { name: 'Confirm' }));
        expect(mockSaveOrgUnit).toHaveBeenCalledWith({
            id: instance.org_unit.id,
            reference_instance_id: instance.id,
            reference_instance_action: 'flag',
        });
    });

    it('removes the flag of the reference submission', async () => {
        const user = userEvent.setup();
        const instance = makeInstance({
            is_instance_of_reference_form: true,
            is_reference_instance: true,
        });
        renderWithThemeAndIntlProvider(
            <ReferenceSubmissionContent currentInstance={instance} />,
        );
        const checkbox = screen.getByRole('checkbox');
        expect(checkbox).toBeChecked();

        await user.click(checkbox);
        expect(mockSaveOrgUnit).not.toHaveBeenCalled();
        expect(
            screen.getByText(
                'Are you sure you want to unlink this reference submission from the orgUnit ?',
            ),
        ).toBeInTheDocument();
        await user.click(screen.getByRole('button', { name: 'Confirm' }));
        expect(mockSaveOrgUnit).toHaveBeenCalledWith(
            expect.objectContaining({ reference_instance_action: 'unflag' }),
        );
    });

    it('changes nothing when the confirmation is cancelled', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <ReferenceSubmissionContent
                currentInstance={makeInstance({
                    is_instance_of_reference_form: true,
                })}
            />,
        );
        await user.click(screen.getByRole('checkbox'));
        await user.click(screen.getByRole('button', { name: 'Cancel' }));
        expect(mockSaveOrgUnit).not.toHaveBeenCalled();
        await waitFor(() =>
            expect(
                screen.queryByTestId('reference-submission-confirm-modal'),
            ).not.toBeInTheDocument(),
        );
    });

    it('cannot be changed without the right to edit the org unit', () => {
        mockCanEditOrgUnit.mockReturnValue(false);
        renderWithThemeAndIntlProvider(
            <ReferenceSubmissionContent
                currentInstance={makeInstance({
                    is_instance_of_reference_form: true,
                })}
            />,
        );
        expect(screen.getByRole('checkbox')).toBeDisabled();
    });

    it('cannot be changed without the permission to update submissions', () => {
        mockCurrentUser.mockReturnValue(withAccess({ permissions: [] }));
        renderWithThemeAndIntlProvider(
            <ReferenceSubmissionContent
                currentInstance={makeInstance({
                    is_instance_of_reference_form: true,
                })}
            />,
        );
        expect(screen.getByRole('checkbox')).toBeDisabled();
    });

    it('cannot be changed on a deleted submission', () => {
        renderWithThemeAndIntlProvider(
            <ReferenceSubmissionContent
                currentInstance={makeInstance({
                    is_instance_of_reference_form: true,
                    deleted: true,
                })}
            />,
        );
        expect(screen.getByRole('checkbox')).toBeDisabled();
    });
});

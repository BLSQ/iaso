import React from 'react';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { DecisionBand } from './DecisionBand';
import { PendingDecision } from './pendingDecision';

const { mockMutate, mockMutateAsync } = vi.hoisted(() => ({
    mockMutate: vi.fn(),
    mockMutateAsync: vi.fn(),
}));

vi.mock('../ValidationWorkflow/useSaveNode', () => ({
    useCompleteNode: () => ({
        mutate: mockMutate,
        mutateAsync: mockMutateAsync,
        isLoading: false,
    }),
    useCompleteNodeByPass: () => ({
        mutateAsync: vi.fn(),
        isLoading: false,
    }),
}));

vi.mock('../ValidationWorkflow/RejectStepButton', () => ({
    RejectStepButton: () => <button type="button">Reject</button>,
}));

const decision: PendingDecision = {
    nodeId: 20,
    stepName: 'District',
    order: 2,
    totalSteps: 3,
    pendingForDays: 4,
    resubmittedAfterRejection: false,
    rejectedByCurrentUser: false,
};

describe('DecisionBand', () => {
    beforeEach(() => {
        mockMutate.mockReset();
        mockMutateAsync.mockReset();
        mockMutateAsync.mockResolvedValue({});
    });

    it('says how long the step has been pending, in the right plural', () => {
        const { rerender } = renderWithThemeAndIntlProvider(
            <DecisionBand instanceId={1} decision={decision} />,
        );
        expect(
            screen.getByText('Step 2 of 3 · District · pending for 4 days'),
        ).toBeInTheDocument();

        rerender(
            <DecisionBand
                instanceId={1}
                decision={{ ...decision, pendingForDays: 1 }}
            />,
        );
        expect(
            screen.getByText('Step 2 of 3 · District · pending for 1 day'),
        ).toBeInTheDocument();
    });

    it('approves the step in one click', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <DecisionBand instanceId={1} decision={decision} />,
        );
        await user.click(
            screen.getByRole('button', { name: 'Approve step 2' }),
        );
        expect(mockMutate).toHaveBeenCalledWith({ approved: true });
    });

    it('approves the step with a comment in the approval dialog', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <DecisionBand instanceId={1} decision={decision} />,
        );
        await user.click(
            screen.getByRole('button', { name: 'Approve with comment' }),
        );
        expect(
            screen.getByRole('heading', { name: 'Approve step 2' }),
        ).toBeInTheDocument();
        expect(
            screen.queryByRole('button', { name: 'Save' }),
        ).not.toBeInTheDocument();
        // the rejection texts are not shown
        expect(
            screen.queryByText(
                'Visible to the submitter and to every validator in the chain.',
            ),
        ).not.toBeInTheDocument();
        // the comment is optional
        expect(screen.getByRole('button', { name: 'Approve' })).toBeEnabled();

        await user.type(
            screen.getByRole('textbox'),
            'Checked with the register',
        );
        await user.click(screen.getByRole('button', { name: 'Approve' }));
        await waitFor(() =>
            expect(mockMutateAsync).toHaveBeenCalledWith({
                approved: true,
                comment: 'Checked with the register',
            }),
        );
    });
});

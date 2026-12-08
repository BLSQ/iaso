import React from 'react';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { RejectSubmissionModal } from './RejectSubmissionModal';

const { mockCompleteNode, mockCompleteByPass, mockValidation } = vi.hoisted(
    () => ({
        mockCompleteNode: vi.fn(),
        mockCompleteByPass: vi.fn(),
        mockValidation: vi.fn(),
    }),
);

vi.mock('Iaso/domains/app/contexts/LocaleContext', () => ({
    useLocale: () => ({ locale: 'en' }),
}));

vi.mock('../../hooks/requests/useGetInstance', () => ({
    useGetInstance: () => ({
        data: {
            created_by: { first_name: 'Jean', last_name: 'Mbala' },
            org_unit: { name: 'CS Kingasani' },
        },
    }),
}));

vi.mock('./useGetSubmissionValidationStatus', () => ({
    useGetSubmissionValidationStatus: () => ({ data: mockValidation() }),
}));

vi.mock('./useSaveNode', () => ({
    useCompleteNode: () => ({
        mutateAsync: mockCompleteNode,
        isLoading: false,
    }),
    useCompleteNodeByPass: () => ({
        mutateAsync: mockCompleteByPass,
        isLoading: false,
    }),
}));

describe('RejectSubmissionModal', () => {
    beforeEach(() => {
        mockCompleteNode.mockReset().mockResolvedValue({});
        mockCompleteByPass.mockReset().mockResolvedValue({});
        mockValidation.mockReturnValue({
            display_name: 'FAC-2026-0412',
            total_steps: 3,
        });
    });

    it('explains who gets the submission back and which steps wait', () => {
        renderWithThemeAndIntlProvider(
            <RejectSubmissionModal
                instanceId={1}
                nodeId={10}
                stepOrder={2}
                closeDialog={vi.fn()}
            />,
        );
        expect(
            screen.getByRole('heading', {
                name: 'Reject submission FAC-2026-0412',
            }),
        ).toBeInTheDocument();
        expect(
            screen.getByText(
                'Rejecting at step 2 sends the submission back to Jean Mbala at CS Kingasani for correction. ' +
                    'Step 3 will not be notified until it is resubmitted and approved again at steps 1 and 2.',
            ),
        ).toBeInTheDocument();
    });

    it('lists several later steps', () => {
        mockValidation.mockReturnValue({ total_steps: 4 });
        renderWithThemeAndIntlProvider(
            <RejectSubmissionModal
                instanceId={1}
                nodeId={10}
                stepOrder={1}
                closeDialog={vi.fn()}
            />,
        );
        expect(
            screen.getByRole('heading', { name: 'Reject submission' }),
        ).toBeInTheDocument();
        expect(
            screen.getByText(
                /Steps 2, 3, and 4 will not be notified until it is resubmitted and approved again at step 1\./,
            ),
        ).toBeInTheDocument();
    });

    it('says nothing about later steps when rejecting the last one', () => {
        renderWithThemeAndIntlProvider(
            <RejectSubmissionModal
                instanceId={1}
                nodeId={10}
                stepOrder={3}
                closeDialog={vi.fn()}
            />,
        );
        expect(screen.queryByText(/will not be notified/)).toBeNull();
    });

    it('requires a reason, counts its characters and rejects with it', async () => {
        const user = userEvent.setup();
        const closeDialog = vi.fn();
        renderWithThemeAndIntlProvider(
            <RejectSubmissionModal
                instanceId={1}
                nodeId={10}
                stepOrder={2}
                closeDialog={closeDialog}
            />,
        );
        const rejectButton = screen.getByRole('button', {
            name: 'Reject submission',
        });
        expect(rejectButton).toBeDisabled();
        expect(screen.getByText('0 characters')).toBeInTheDocument();

        await user.type(screen.getByRole('textbox'), '  Facture illisible ');
        expect(screen.getByText('20 characters')).toBeInTheDocument();
        await user.click(rejectButton);

        expect(mockCompleteNode).toHaveBeenCalledWith({
            approved: false,
            comment: 'Facture illisible',
        });
        expect(closeDialog).toHaveBeenCalled();
    });

    it('rejects a later step through the bypass', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <RejectSubmissionModal
                instanceId={1}
                nodeSlug="national"
                stepOrder={3}
                closeDialog={vi.fn()}
            />,
        );
        await user.type(screen.getByRole('textbox'), 'Doublon');
        await user.click(
            screen.getByRole('button', { name: 'Reject submission' }),
        );
        expect(mockCompleteByPass).toHaveBeenCalledWith({
            approved: false,
            node: 'national',
            comment: 'Doublon',
        });
        expect(mockCompleteNode).not.toHaveBeenCalled();
    });

    it('keeps a blank reason from rejecting', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <RejectSubmissionModal
                instanceId={1}
                nodeId={10}
                stepOrder={2}
                closeDialog={vi.fn()}
            />,
        );
        await user.type(screen.getByRole('textbox'), '   ');
        expect(
            screen.getByRole('button', { name: 'Reject submission' }),
        ).toBeDisabled();
    });
});

import React from 'react';
import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Timeline } from 'Iaso/domains/validationWorkflowsConfiguration/types/validationNodes';
import { renderWithThemeAndIntlProvider } from '../../../../../../../tests/helpers';
import { StepComment } from './StepComment';
import { StepState } from './validationStepsUtils';

const renderComment = (state: StepState, comment?: string) => {
    const item: Timeline = {
        id: 1,
        name: 'District',
        node_template_slug: 'district',
        created_at: '2026-03-12T09:22:00Z',
        updated_at: '2026-03-12T09:22:00Z',
        type: 'TIMELINE',
        user_can_do_actions: false,
        order: 1,
        comment,
    };
    return renderWithThemeAndIntlProvider(
        <StepComment step={{ item, state, canAct: false }} />,
    );
};

describe('StepComment', () => {
    it('shows the reason of a rejection', () => {
        renderComment('rejected', 'Montant incorrect');
        expect(screen.getByText('Reason for rejection')).toBeInTheDocument();
        expect(screen.getByText('Montant incorrect')).toBeInTheDocument();
    });

    it('shows the comment of an approval', () => {
        renderComment('approved', 'Vérifié avec le registre');
        expect(screen.getByText('Comment')).toBeInTheDocument();
        expect(
            screen.getByText('Vérifié avec le registre'),
        ).toBeInTheDocument();
    });

    it('shows nothing without a comment', () => {
        const { container } = renderComment('approved', '  ');
        expect(container).toBeEmptyDOMElement();
    });
});

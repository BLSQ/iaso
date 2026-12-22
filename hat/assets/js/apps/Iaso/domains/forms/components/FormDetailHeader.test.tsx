import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import {
    FormDetailHeaderActions,
    FormDetailHeaderTitle,
} from './FormDetailHeader';

vi.mock('../../../components/DisplayIfUserHasPerm', () => ({
    DisplayIfUserHasPerm: ({ children }: { children: React.ReactNode }) =>
        children,
}));

vi.mock('../../../components/nav/LinkWithLocationForwardRef', () => {
    const LinkWithLocationForwardRef = React.forwardRef<
        HTMLAnchorElement,
        { to: string; children: React.ReactNode }
    >(({ to, children, ...props }, ref) => (
        <a ref={ref} href={to} {...props}>
            {children}
        </a>
    ));
    LinkWithLocationForwardRef.displayName = 'LinkWithLocationForwardRef';
    return { LinkWithLocationForwardRef };
});

vi.mock('../../users/utils', () => ({
    userHasAccessToModule: () => true,
}));

const renderActions = (props: Record<string, any> = {}) => {
    const onCancel = vi.fn();
    const onSave = vi.fn();
    renderWithThemeAndIntlProvider(
        <FormDetailHeaderActions
            formId={5}
            cancelDisabled={false}
            saveDisabled={false}
            onCancel={onCancel}
            onSave={onSave}
            {...props}
        />,
    );
    return { onCancel, onSave };
};

describe('FormDetailHeaderTitle', () => {
    it('displays the name of the form without unsaved changes badge', () => {
        renderWithThemeAndIntlProvider(
            <FormDetailHeaderTitle
                name="Household survey"
                isModified={false}
            />,
        );
        expect(
            screen.getByRole('heading', { name: 'Household survey' }),
        ).toBeInTheDocument();
        expect(
            screen.queryByTestId('form-detail-unsaved'),
        ).not.toBeInTheDocument();
    });

    it('displays the unsaved changes badge when the form is modified', () => {
        renderWithThemeAndIntlProvider(
            <FormDetailHeaderTitle name="Household survey" isModified />,
        );
        expect(screen.getByTestId('form-detail-unsaved')).toHaveTextContent(
            'Unsaved changes',
        );
    });

    it('falls back to "New form" while the name is empty', () => {
        renderWithThemeAndIntlProvider(
            <FormDetailHeaderTitle name="  " isModified={false} />,
        );
        expect(
            screen.getByRole('heading', { name: 'New form' }),
        ).toBeInTheDocument();
    });
});

describe('FormDetailHeaderActions', () => {
    it('displays the links of a saved form', () => {
        renderActions();
        expect(screen.getByText('Form AI')).toBeInTheDocument();
        expect(screen.getByText('Submissions')).toBeInTheDocument();
        expect(screen.getByText('History')).toBeInTheDocument();
    });

    it('has no links for a new form', () => {
        renderActions({ formId: undefined });
        expect(screen.queryByText('Submissions')).not.toBeInTheDocument();
        expect(screen.queryByText('History')).not.toBeInTheDocument();
    });

    it('cancels and saves', () => {
        const { onCancel, onSave } = renderActions();
        fireEvent.click(screen.getByText('Cancel'));
        fireEvent.click(screen.getByText('Save'));
        expect(onCancel).toHaveBeenCalledTimes(1);
        expect(onSave).toHaveBeenCalledTimes(1);
    });
});

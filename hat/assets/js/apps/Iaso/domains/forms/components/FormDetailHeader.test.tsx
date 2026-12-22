import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { FormDetailHeader } from './FormDetailHeader';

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

const renderHeader = (props: Record<string, any> = {}) => {
    const onCancel = vi.fn();
    const onSave = vi.fn();
    renderWithThemeAndIntlProvider(
        <FormDetailHeader
            title="Period & submission deadline"
            formId={5}
            isModified={false}
            showCancel
            cancelDisabled={false}
            saveDisabled={false}
            onCancel={onCancel}
            onSave={onSave}
            {...props}
        />,
    );
    return { onCancel, onSave };
};

describe('FormDetailHeader', () => {
    it('displays the title and the links of a saved form', () => {
        renderHeader();
        expect(
            screen.getByRole('heading', {
                name: 'Period & submission deadline',
            }),
        ).toBeInTheDocument();
        expect(screen.getByText('Submissions')).toBeInTheDocument();
        expect(screen.getByText('History')).toBeInTheDocument();
    });

    it('has no unsaved changes badge when the form is not modified', () => {
        renderHeader();
        expect(
            screen.queryByTestId('form-detail-unsaved'),
        ).not.toBeInTheDocument();
    });

    it('displays the unsaved changes badge when the form is modified', () => {
        renderHeader({ isModified: true });
        expect(screen.getByTestId('form-detail-unsaved')).toHaveTextContent(
            'Unsaved changes',
        );
    });

    it('has no links for a new form', () => {
        renderHeader({ formId: undefined });
        expect(screen.queryByText('Submissions')).not.toBeInTheDocument();
        expect(screen.queryByText('History')).not.toBeInTheDocument();
    });

    it('cancels and saves', () => {
        const { onCancel, onSave } = renderHeader();
        fireEvent.click(screen.getByText('Cancel'));
        fireEvent.click(screen.getByText('Save'));
        expect(onCancel).toHaveBeenCalledTimes(1);
        expect(onSave).toHaveBeenCalledTimes(1);
    });
});

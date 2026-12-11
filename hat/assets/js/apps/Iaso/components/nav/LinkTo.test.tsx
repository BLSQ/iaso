import React from 'react';
import { screen } from '@testing-library/react';
import { textPlaceholder } from 'bluesquare-components';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../tests/helpers';
import { LinkTo } from './LinkTo';

const renderLink = (ui: React.ReactElement) =>
    renderWithThemeAndIntlProvider(<MemoryRouter>{ui}</MemoryRouter>);

describe('LinkTo', () => {
    it('renders a link when the condition is met', () => {
        renderLink(
            <LinkTo
                condition
                url="/orgunits/detail/orgUnitId/3"
                text="Mons"
                linkStyle={{ color: 'white' }}
            />,
        );

        const link = screen.getByRole('link', { name: 'Mons' });
        expect(link).toHaveAttribute('href', '/orgunits/detail/orgUnitId/3');
        expect(link).toHaveStyle({
            cursor: 'pointer',
            color: 'rgb(255, 255, 255)',
        });
    });

    it('shows the text without a link when the condition is not met', () => {
        renderLink(
            <LinkTo
                condition={false}
                url="/orgunits/detail/orgUnitId/3"
                text="Mons"
            />,
        );

        expect(screen.getByText('Mons')).toBeInTheDocument();
        expect(screen.queryByRole('link')).not.toBeInTheDocument();
    });

    it('shows the placeholder when there is no text', () => {
        renderLink(<LinkTo condition={false} url="/orgunits/detail" />);

        expect(screen.getByText(textPlaceholder)).toBeInTheDocument();
    });
});

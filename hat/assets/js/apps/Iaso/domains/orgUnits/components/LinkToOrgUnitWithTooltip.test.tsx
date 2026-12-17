import React, { ReactElement } from 'react';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { textPlaceholder } from 'bluesquare-components';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { ORG_UNITS } from '../../../utils/permissions';
import { useCurrentUser, User } from '../../../utils/usersUtils';
import { OrgUnit } from '../types/orgUnit';
import { LinkToOrgUnitWithTooltip } from './LinkToOrgUnitWithTooltip';

vi.mock('../../../utils/usersUtils', async importOriginal => {
    const actual =
        await importOriginal<typeof import('../../../utils/usersUtils')>();
    return {
        ...actual,
        useCurrentUser: vi.fn(),
    };
});

const userWithOrgUnits = {
    permissions: [ORG_UNITS],
    is_superuser: false,
} as User;

const userWithoutPermission = {
    permissions: [],
    is_superuser: false,
} as User;

const mons = {
    id: 3,
    name: 'Mons',
    org_unit_type_name: 'District',
    validation_status: 'VALID',
} as OrgUnit;

const renderLink = (ui: ReactElement) =>
    renderWithThemeAndIntlProvider(<MemoryRouter>{ui}</MemoryRouter>);

describe('LinkToOrgUnitWithTooltip', () => {
    beforeEach(() => {
        vi.mocked(useCurrentUser).mockReturnValue(userWithOrgUnits);
    });

    it('links to the org unit detail when the user can see org units', () => {
        renderLink(<LinkToOrgUnitWithTooltip orgUnit={mons} />);

        expect(screen.getByRole('link', { name: 'Mons' })).toHaveAttribute(
            'href',
            '/orgunits/detail/orgUnitId/3',
        );
    });

    it('keeps the given params in the link', () => {
        renderLink(
            <LinkToOrgUnitWithTooltip orgUnit={mons} params={{ tab: 'map' }} />,
        );

        expect(screen.getByRole('link', { name: 'Mons' })).toHaveAttribute(
            'href',
            '/orgunits/detail/orgUnitId/3/tab/map',
        );
    });

    it('shows the name without a link when the user cannot see org units', () => {
        vi.mocked(useCurrentUser).mockReturnValue(userWithoutPermission);
        renderLink(<LinkToOrgUnitWithTooltip orgUnit={mons} />);

        expect(screen.getByText('Mons')).toBeInTheDocument();
        expect(screen.queryByRole('link')).not.toBeInTheDocument();
    });

    it('shows the placeholder when there is no org unit', () => {
        renderLink(<LinkToOrgUnitWithTooltip />);

        expect(screen.getByText(textPlaceholder)).toBeInTheDocument();
        expect(screen.queryByRole('link')).not.toBeInTheDocument();
    });

    it('shows the org unit details in the tooltip', async () => {
        renderLink(<LinkToOrgUnitWithTooltip orgUnit={mons} />);

        await userEvent.hover(screen.getByRole('link', { name: 'Mons' }));

        const tooltip = await screen.findByRole('tooltip');
        expect(tooltip).toHaveTextContent('Mons');
        expect(tooltip).toHaveTextContent('District');
        expect(tooltip).toHaveTextContent('Id 3');
        expect(tooltip).toHaveTextContent('Validated');
    });
});

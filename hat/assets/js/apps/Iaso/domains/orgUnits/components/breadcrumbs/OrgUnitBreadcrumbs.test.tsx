import React from 'react';
import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { OrgUnit } from '../../types/orgUnit';
import { OrgUnitBreadcrumbs } from './OrgUnitBreadcrumbs';

vi.mock('../LinkToOrgUnitWithTooltip', () => ({
    LinkToOrgUnitWithTooltip: ({
        orgUnit,
        replace,
        params,
    }: {
        orgUnit: { id: number; name: string };
        replace?: boolean;
        params?: Record<string, string>;
    }) => (
        <a
            href={`/orgUnitId/${orgUnit.id}`}
            data-testid={`breadcrumb-link-${orgUnit.id}`}
            data-replace={String(replace)}
            data-params={JSON.stringify(params ?? {})}
        >
            {orgUnit.name}
        </a>
    ),
}));

const belgium = {
    id: 1,
    name: 'Belgium',
} as OrgUnit;

const hainaut = {
    id: 2,
    name: 'Hainaut',
    parent: belgium,
} as OrgUnit;

const mons = {
    id: 3,
    name: 'Mons',
    parent: hainaut,
} as OrgUnit;

describe('OrgUnitBreadcrumbs', () => {
    it('links ancestors with replace={false} and shows the current org unit as text', () => {
        renderWithThemeAndIntlProvider(
            <OrgUnitBreadcrumbs orgUnit={mons} replace={false} />,
        );

        const belgiumLink = screen.getByTestId('breadcrumb-link-1');
        const hainautLink = screen.getByTestId('breadcrumb-link-2');

        expect(belgiumLink).toHaveTextContent('Belgium');
        expect(belgiumLink).toHaveAttribute('data-replace', 'false');
        expect(hainautLink).toHaveTextContent('Hainaut');
        expect(hainautLink).toHaveAttribute('data-replace', 'false');
        expect(
            screen.queryByTestId('breadcrumb-link-3'),
        ).not.toBeInTheDocument();
        expect(screen.getByText('Mons')).toBeInTheDocument();
    });

    it('replaces history on ancestor links by default', () => {
        renderWithThemeAndIntlProvider(<OrgUnitBreadcrumbs orgUnit={mons} />);

        expect(screen.getByTestId('breadcrumb-link-1')).toHaveAttribute(
            'data-replace',
            'true',
        );
        expect(screen.getByTestId('breadcrumb-link-2')).toHaveAttribute(
            'data-replace',
            'true',
        );
    });

    it('forwards params to ancestor links', () => {
        renderWithThemeAndIntlProvider(
            <OrgUnitBreadcrumbs orgUnit={mons} params={{ tab: 'map' }} />,
        );

        expect(screen.getByTestId('breadcrumb-link-1')).toHaveAttribute(
            'data-params',
            JSON.stringify({ tab: 'map' }),
        );
        expect(screen.getByTestId('breadcrumb-link-2')).toHaveAttribute(
            'data-params',
            JSON.stringify({ tab: 'map' }),
        );
    });

    it('renders a root org unit without a link', () => {
        renderWithThemeAndIntlProvider(
            <OrgUnitBreadcrumbs orgUnit={belgium} replace={false} />,
        );

        expect(screen.queryByRole('link')).not.toBeInTheDocument();
        expect(screen.getByText('Belgium')).toBeInTheDocument();
    });
});

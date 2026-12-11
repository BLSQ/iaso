import React from 'react';
import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { OrgUnit, OrgUnitStatus } from '../../types/orgUnit';
import { BreadcrumbTooltip } from './BreadcrumbTooltip';

const orgUnit = (status?: OrgUnitStatus | string): OrgUnit =>
    ({
        id: 3,
        name: 'Mons',
        org_unit_type_name: 'District',
        validation_status: status,
    }) as OrgUnit;

const chipClassName = (label: string): string =>
    screen.getByText(label).closest('.MuiChip-root')?.className ?? '';

describe('BreadcrumbTooltip', () => {
    it('renders nothing without an org unit', () => {
        const { container } = renderWithThemeAndIntlProvider(
            <BreadcrumbTooltip />,
        );

        expect(container).toBeEmptyDOMElement();
    });

    it('shows the name, the type and the id', () => {
        renderWithThemeAndIntlProvider(
            <BreadcrumbTooltip orgUnit={orgUnit('VALID')} />,
        );

        expect(screen.getByText('Mons')).toBeInTheDocument();
        expect(screen.getByText('District')).toBeInTheDocument();
        expect(screen.getByText('Id 3')).toBeInTheDocument();
    });

    it.each([
        ['VALID', 'Validated', 'MuiChip-colorSuccess'],
        ['NEW', 'New', 'MuiChip-colorWarning'],
        ['REJECTED', 'Rejected', 'MuiChip-colorError'],
    ] as const)('labels a %s org unit as %s', (status, label, colorClass) => {
        renderWithThemeAndIntlProvider(
            <BreadcrumbTooltip orgUnit={orgUnit(status)} />,
        );

        expect(screen.getByText(label)).toBeInTheDocument();
        expect(chipClassName(label)).toContain(colorClass);
    });

    it('shows an unknown status as it is', () => {
        renderWithThemeAndIntlProvider(
            <BreadcrumbTooltip orgUnit={orgUnit('PENDING')} />,
        );

        expect(screen.getByText('PENDING')).toBeInTheDocument();
        expect(chipClassName('PENDING')).toContain('MuiChip-colorDefault');
    });

    it('hides the status chip when the org unit has no status', () => {
        const { container } = renderWithThemeAndIntlProvider(
            <BreadcrumbTooltip orgUnit={orgUnit()} />,
        );

        expect(screen.getByText('Mons')).toBeInTheDocument();
        expect(
            container.querySelector('.MuiChip-root'),
        ).not.toBeInTheDocument();
    });
});

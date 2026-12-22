import React, { FunctionComponent } from 'react';
import { renderHook, screen } from '@testing-library/react';
import userEvent, {
    PointerEventsCheckLevel,
} from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
    QueryClientWrapperWithIntlProvider,
    renderWithThemeAndIntlProvider,
    setLocale,
} from '../../../../tests/helpers';
import { OrgUnit } from '../orgUnits/types/orgUnit';
import { LinksDetails } from './components/LinkDetails';
import { useLinksTableColumns } from './config';
import { AlgorithmRun, Link } from './types';

const mockCurrentUser = vi.fn();
const mockValidateLink = vi.fn();

vi.mock('Iaso/utils/usersUtils', async () => {
    const actual = await vi.importActual('Iaso/utils/usersUtils');
    return { ...actual, useCurrentUser: () => mockCurrentUser() };
});

vi.mock('./hooks/useValidateLink', () => ({
    useValidateLink: () => ({ mutateAsync: mockValidateLink }),
}));

// mocked away below (LinksCompare), so the org units only need an id and a name
const brabant = { id: 1, name: 'Brabant' } as OrgUnit;
const brabantV2 = { id: 2, name: 'Brabant (v2)' } as OrgUnit;

const link: Link = {
    id: 7,
    validated: false,
    similarity_score: 95,
    source: brabantV2,
    destination: brabant,
    created_at: 1797840023,
    updated_at: 1797840023,
    validation_date: '2026-12-21T08:00:23Z',
    algorithm_run: { id: 1 } as AlgorithmRun,
};

vi.mock('./hooks/useGetLinkDetails', () => ({
    useGetLinkDetails: () => ({ data: link, isFetching: false }),
}));

vi.mock('./components/LinksCompareComponent', () => ({
    LinksCompare: () => <div />,
}));

// Disabled MUI controls have pointer-events: none: click through it, as a determined user could, and check nothing is sent.
const clickEvenIfDisabled = (element: Element) =>
    userEvent
        .setup({ pointerEventsCheck: PointerEventsCheckLevel.Never })
        .click(element);

const userWith = (permissions: string[]) => ({
    id: 1,
    is_superuser: false,
    permissions,
});

const renderValidatedCell = () => {
    const { result } = renderHook(
        () => useLinksTableColumns(mockValidateLink),
        { wrapper: QueryClientWrapperWithIntlProvider },
    );
    const column = result.current.find(c => c.accessor === 'validated');
    const Cell = column!.Cell as FunctionComponent<{
        row: { original: Link };
        value: boolean;
    }>;
    renderWithThemeAndIntlProvider(
        <Cell row={{ original: link }} value={link.validated} />,
    );
    return screen.getByRole('checkbox');
};

describe('Link validation controls', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        setLocale('en');
    });

    describe('with the links permission', () => {
        beforeEach(() => {
            mockCurrentUser.mockReturnValue(
                userWith(['iaso_org_units', 'iaso_links']),
            );
        });

        it('lets the user validate a link from the table checkbox', async () => {
            const checkbox = renderValidatedCell();

            expect(checkbox).toBeEnabled();
            await userEvent.click(checkbox);
            expect(mockValidateLink).toHaveBeenCalledWith(link);
        });

        it('lets the user validate a link from the link details', async () => {
            renderWithThemeAndIntlProvider(<LinksDetails link={link} />);
            const button = screen.getByRole('button', {
                name: /not validated/i,
            });

            expect(button).toBeEnabled();
            await userEvent.click(button);
            expect(mockValidateLink).toHaveBeenCalledWith(link);
        });
    });

    describe('without the links permission (org unit details page)', () => {
        beforeEach(() => {
            mockCurrentUser.mockReturnValue(userWith(['iaso_org_units']));
        });

        it('shows the table checkbox read-only', async () => {
            const checkbox = renderValidatedCell();

            expect(checkbox).toBeDisabled();
            expect(checkbox).not.toBeChecked();
            await clickEvenIfDisabled(checkbox);
            expect(mockValidateLink).not.toHaveBeenCalled();
        });

        it('shows the validation status in the link details without letting the user change it', async () => {
            renderWithThemeAndIntlProvider(<LinksDetails link={link} />);
            const button = screen.getByRole('button', {
                name: /not validated/i,
            });

            expect(button).toBeDisabled();
            await clickEvenIfDisabled(button);
            expect(mockValidateLink).not.toHaveBeenCalled();
        });
    });
});

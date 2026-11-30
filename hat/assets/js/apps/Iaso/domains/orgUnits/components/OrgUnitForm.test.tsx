import React from 'react';
import { fireEvent, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { adaptIfNeededParentErrors, OrgUnitForm } from './OrgUnitForm';

// The real OrgUnitInfos needs a lot of requests and heavy inputs: this stub
// only exposes the save button and the errors of the fields under test.
vi.mock('./OrgUnitInfos', () => ({
    OrgUnitInfos: ({ orgUnitState, handleSave }: any) => (
        <div>
            <button type="button" onClick={handleSave}>
                save
            </button>
            <div data-testid="parent-errors">
                {orgUnitState.parent.errors.join(' | ')}
            </div>
            <div data-testid="name-errors">
                {orgUnitState.name.errors.join(' | ')}
            </div>
        </div>
    ),
}));

const orgUnit: any = {
    id: 2,
    name: 'Brussels',
    org_unit_type_id: 1,
    groups: [],
    aliases: [],
    validation_status: 'VALID',
    parent: { id: 1, name: 'Belgium' },
};

const renderFormFailingWith = (details: Record<string, string>[]) => {
    const saveOrgUnit = vi.fn((_orgUnit, _onSuccess, onError) =>
        onError({ status: 400, details }),
    );
    renderWithThemeAndIntlProvider(
        <OrgUnitForm
            orgUnit={orgUnit}
            orgUnitTypes={[]}
            groups={[]}
            saveOrgUnit={saveOrgUnit}
            params={{ orgUnitId: '2' }}
            onResetOrgUnit={vi.fn()}
            isFetchingOrgUnitTypes={false}
            isFetchingGroups={false}
        />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'save' }));
};

describe('OrgUnitForm', () => {
    it('shows a parent_id error from the API on the parent field', () => {
        renderFormFailingWith([
            {
                errorKey: 'parent_id',
                errorMessage:
                    'An org unit cannot be moved under itself or one of its descendants',
            },
        ]);

        expect(screen.getByTestId('parent-errors').textContent).toBe(
            'An org unit cannot be moved under itself or one of its descendants',
        );
    });

    it('shows the other API errors on the field with the same name', () => {
        renderFormFailingWith([
            { errorKey: 'name', errorMessage: 'Name is required' },
        ]);

        expect(screen.getByTestId('name-errors').textContent).toBe(
            'Name is required',
        );
        expect(screen.getByTestId('parent-errors').textContent).toBe('');
    });
});

describe('adaptIfNeededParentErrors', () => {
    it('maps the parent_id error key of the API to the parent field', () => {
        expect(adaptIfNeededParentErrors('parent_id')).toBe('parent');
    });

    it('keeps the other error keys', () => {
        expect(adaptIfNeededParentErrors('name')).toBe('name');
        expect(adaptIfNeededParentErrors('org_unit_type_id')).toBe(
            'org_unit_type_id',
        );
    });
});

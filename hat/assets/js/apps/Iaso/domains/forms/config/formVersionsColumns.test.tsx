import React from 'react';
import { renderHook, screen } from '@testing-library/react';
import { Column } from 'bluesquare-components';
import { IntlProvider } from 'react-intl';
import { describe, expect, it } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { getFormVersionsCellProps, useFormVersionsTableColumns } from '.';

const getColumns = (): Column[] => {
    const { result } = renderHook(
        () => useFormVersionsTableColumns({ formId: '1', periodType: 'DAY' }),
        {
            wrapper: ({ children }) => (
                <IntlProvider locale="en" messages={{}}>
                    {children}
                </IntlProvider>
            ),
        },
    );
    return result.current;
};

const renderCell = (id: string, value: unknown) => {
    const column = getColumns().find(col => col.id === id);
    const Cell = column?.Cell as React.FC<any>;
    return renderWithThemeAndIntlProvider(<Cell value={value} />);
};

describe('useFormVersionsTableColumns cells', () => {
    it('truncates the version id on one line', () => {
        renderCell('version_id', 'a-very-long-version-id');
        expect(screen.getByText('a-very-long-version-id')).toHaveStyle({
            whiteSpace: 'nowrap',
            textOverflow: 'ellipsis',
        });
    });

    it('truncates the user name on one line', () => {
        renderCell('created_by__username', {
            user_name: 'jdoe',
            first_name: 'John',
            last_name: 'Doe',
        });
        expect(screen.getByText(/jdoe/)).toHaveStyle({
            whiteSpace: 'nowrap',
            textOverflow: 'ellipsis',
        });
    });

    it('shows a placeholder when there is no user', () => {
        renderCell('updated_by__username', null);
        expect(screen.getByText('--')).toBeInTheDocument();
    });

    it('keeps the period on one line', () => {
        renderCell('start_period', '2024-01-01');
        expect(screen.getByText('2024-01-01')).toHaveStyle({
            whiteSpace: 'nowrap',
        });
    });

    it('keeps the date on one line', () => {
        renderCell('created_at', 1700000000);
        const cell = document.querySelector('span');
        expect(cell).toHaveStyle({ whiteSpace: 'nowrap' });
        expect(cell?.textContent).not.toBe('--');
    });
});

describe('getFormVersionsCellProps', () => {
    it.each(['version_id', 'created_by__username', 'updated_by__username'])(
        'keeps the %s column from widening the table',
        id => {
            expect(getFormVersionsCellProps({ column: { id } })).toEqual({
                style: { maxWidth: 0 },
            });
        },
    );

    it('leaves the other columns as they are', () => {
        expect(
            getFormVersionsCellProps({ column: { id: 'created_at' } }),
        ).toEqual({});
    });
});

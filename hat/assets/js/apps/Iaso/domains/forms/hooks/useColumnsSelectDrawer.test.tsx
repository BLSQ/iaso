import { renderHook, act } from '@testing-library/react';
import { Column } from 'bluesquare-components';
import { describe, expect, it, vi } from 'vitest';
import { FORM_VERSIONS_COLUMNS_SELECT_CONFIG } from '../constants';
import { FormsParams } from '../types/forms';
import { useColumnsSelectDrawer } from './useColumnsSelectDrawer';
import { DEFAULT_VISIBLE_COLUMNS } from './useGetForms';

const mockRedirectToReplace = vi.fn();

vi.mock('bluesquare-components', async importOriginal => {
    const actual =
        await importOriginal<typeof import('bluesquare-components')>();
    return {
        ...actual,
        useRedirectToReplace: () => mockRedirectToReplace,
    };
});

const columns = [
    { id: 'projects', Header: 'Projects' },
    { id: 'name', Header: 'Name' },
    { id: 'updated_at', Header: 'Updated' },
    { id: 'org_unit_types', Header: 'Type' },
    { id: 'period_type', Header: 'Period type' },
    { id: 'single_per_period', Header: 'Single per period' },
    { id: 'instances_count', Header: 'Submissions' },
    { id: 'actions', Header: 'Actions' },
] as Column[];

const params = {
    pageSize: '10',
    order: '-updated_at',
    page: '1',
} as FormsParams;

describe('useColumnsSelectDrawer', () => {
    it('defaults active options to DEFAULT_VISIBLE_COLUMNS', () => {
        const { result } = renderHook(() =>
            useColumnsSelectDrawer(columns, params, '/forms'),
        );

        const activeKeys = result.current.options
            .filter(option => option.active)
            .map(option => option.key);
        expect(activeKeys.sort()).toEqual([...DEFAULT_VISIBLE_COLUMNS].sort());
        expect(activeKeys).not.toContain('period_type');
        expect(activeKeys).not.toContain('single_per_period');
        expect(activeKeys).not.toContain('instances_count');
    });

    it('attaches warnings to matching options', () => {
        const { result } = renderHook(() =>
            useColumnsSelectDrawer(columns, params, '/forms', {
                instances_count: 'slow',
            }),
        );

        const submissions = result.current.options.find(
            option => option.key === 'instances_count',
        );
        expect(submissions?.warning).toBe('slow');
        expect(
            result.current.options.find(option => option.key === 'name')
                ?.warning,
        ).toBeUndefined();
    });

    it('excludes actions from selectable options but keeps it in visibleColumns', () => {
        const { result } = renderHook(() =>
            useColumnsSelectDrawer(columns, params, '/forms'),
        );

        expect(
            result.current.options.find(option => option.key === 'actions'),
        ).toBeUndefined();
        expect(
            result.current.visibleColumns.some(
                column => column.id === 'actions',
            ),
        ).toBe(true);
    });

    it('applies selected fields to the url', () => {
        const { result } = renderHook(() =>
            useColumnsSelectDrawer(columns, params, '/forms'),
        );

        act(() => {
            result.current.setOptions(
                result.current.options.map(option =>
                    option.key === 'period_type'
                        ? { ...option, active: true }
                        : option,
                ),
            );
        });

        act(() => {
            result.current.handleApplyOptions();
        });

        expect(mockRedirectToReplace).toHaveBeenCalledWith(
            '/forms',
            expect.objectContaining({
                fields: expect.stringContaining('period_type'),
            }),
        );
    });

    describe('with a custom config', () => {
        const versionColumns = [
            { id: 'version_id', Header: 'Version' },
            { id: 'created_at', Header: 'Created' },
            { id: 'start_period', Header: 'Start period' },
            { id: 'actions', Header: 'Actions' },
        ] as Column[];
        const config = {
            defaultVisibleColumns: ['version_id', 'created_at'],
            lockedColumns: ['version_id'],
            fieldsParam: 'versionsFields',
        };

        it('uses the given default columns', () => {
            const { result } = renderHook(() =>
                useColumnsSelectDrawer(
                    versionColumns,
                    {},
                    '/forms/detail',
                    undefined,
                    config,
                ),
            );
            expect(
                result.current.visibleColumns.map(column => column.id),
            ).toEqual(['version_id', 'created_at', 'actions']);
        });

        it('reads the selection from its own url param', () => {
            const { result } = renderHook(() =>
                useColumnsSelectDrawer(
                    versionColumns,
                    { fields: 'created_at', versionsFields: 'start_period' },
                    '/forms/detail',
                    undefined,
                    config,
                ),
            );
            expect(
                result.current.visibleColumns.map(column => column.id),
            ).toEqual(['version_id', 'start_period', 'actions']);
        });

        it('keeps locked columns active and disabled', () => {
            const { result } = renderHook(() =>
                useColumnsSelectDrawer(
                    versionColumns,
                    { versionsFields: 'created_at' },
                    '/forms/detail',
                    undefined,
                    config,
                ),
            );
            const version = result.current.options.find(
                option => option.key === 'version_id',
            );
            expect(version).toMatchObject({ active: true, disabled: true });
            expect(result.current.isDisabled).toBe(true);
        });

        it('applies the selection to its own url param', () => {
            const { result } = renderHook(() =>
                useColumnsSelectDrawer(
                    versionColumns,
                    { tab: 'versions' },
                    '/forms/detail',
                    undefined,
                    config,
                ),
            );
            act(() => {
                result.current.setOptions(
                    result.current.options.map(option =>
                        option.key === 'start_period'
                            ? { ...option, active: true }
                            : option,
                    ),
                );
            });
            expect(result.current.isDisabled).toBe(false);
            act(() => {
                result.current.handleApplyOptions();
            });
            expect(mockRedirectToReplace).toHaveBeenCalledWith(
                '/forms/detail',
                {
                    tab: 'versions',
                    versionsFields: 'version_id,created_at,start_period',
                },
            );
        });
    });

    describe('with the form versions config', () => {
        const versionColumns = [
            { id: 'version_id', Header: 'Version' },
            { id: 'created_at', Header: 'Created' },
            { id: 'updated_at', Header: 'Updated' },
            { id: 'actions', Header: 'Actions' },
        ] as Column[];

        it('lets the version column be hidden', () => {
            const { result } = renderHook(() =>
                useColumnsSelectDrawer(
                    versionColumns,
                    { versionsFields: 'created_at,updated_at' },
                    '/forms/detail',
                    undefined,
                    FORM_VERSIONS_COLUMNS_SELECT_CONFIG,
                ),
            );
            const versionOption = result.current.options.find(
                option => option.key === 'version_id',
            );
            expect(versionOption).toMatchObject({
                active: false,
                disabled: false,
            });
            expect(
                result.current.visibleColumns.map(column => column.id),
            ).toEqual(['created_at', 'updated_at', 'actions']);
        });
    });
});

import React from 'react';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { FeatureFlag } from '../types/featureFlag';
import { Project } from '../types/project';
import { CreateEditProjectDialog } from './CreateEditProjectDialog';

const featureFlag = (id: number, code: string, name: string): FeatureFlag => ({
    id,
    code,
    name,
    category: 'DCO',
    description: '',
    configuration_schema: null,
    is_dangerous: false,
});

const requireAuthentication = featureFlag(
    1,
    'REQUIRE_AUTHENTICATION',
    'Authentication',
);
const zipSync = featureFlag(
    2,
    'MOBILE_SYNCHRONIZE_WITH_ZIP',
    'Synchronize with zip',
);
const takeGps = featureFlag(3, 'TAKE_GPS_ON_FORM', 'Take GPS');
const featureFlags = [requireAuthentication, zipSync, takeGps];

vi.mock('../hooks/requests', () => ({
    useGetFeatureFlags: () => ({
        data: featureFlags,
        isFetching: false,
    }),
}));

vi.mock('../../../utils/usersUtils', async importOriginal => {
    const actual =
        await importOriginal<typeof import('../../../utils/usersUtils')>();
    return {
        ...actual,
        useCurrentUser: () => ({}),
    };
});

const saveProject = vi.fn();

const renderDialog = ({
    dialogType = 'create',
    initialData,
}: {
    dialogType?: string;
    initialData?: Project;
} = {}) =>
    renderWithThemeAndIntlProvider(
        <CreateEditProjectDialog
            dialogType={dialogType}
            closeDialog={vi.fn()}
            isOpen
            initialData={initialData}
            saveProject={saveProject}
        />,
    );

describe('CreateEditProjectDialog default feature flags', () => {
    beforeEach(() => {
        saveProject.mockReset();
        saveProject.mockResolvedValue({});
    });

    it('pre-ticks authentication and zip sync when creating a project', async () => {
        const user = userEvent.setup();
        renderDialog();

        await user.type(
            await screen.findByLabelText(/Project name/i),
            'Belgium survey',
        );
        await user.type(screen.getByLabelText(/App ID/i), 'be.survey');
        await user.click(screen.getByRole('button', { name: 'Save' }));

        await waitFor(() => {
            expect(saveProject).toHaveBeenCalledTimes(1);
        });
        expect(saveProject.mock.calls[0][0].feature_flags).toEqual([
            requireAuthentication,
            zipSync,
        ]);
    });

    it('lets the admin untick a default flag before saving', async () => {
        const user = userEvent.setup();
        renderDialog();

        await screen.findByLabelText(/Project name/i);
        await user.click(screen.getByRole('tab', { name: 'Feature flags' }));
        await user.type(
            screen.getByRole('textbox', { name: /search/i }),
            'zip',
        );
        await user.click(
            document.getElementById(
                'featureFlag-checkbox-MOBILE_SYNCHRONIZE_WITH_ZIP',
            ) as HTMLElement,
        );

        await user.click(screen.getByRole('tab', { name: 'Infos' }));
        await user.type(
            screen.getByLabelText(/Project name/i),
            'Belgium survey',
        );
        await user.type(screen.getByLabelText(/App ID/i), 'be.survey');
        await user.click(screen.getByRole('button', { name: 'Save' }));

        await waitFor(() => {
            expect(saveProject).toHaveBeenCalledTimes(1);
        });
        expect(saveProject.mock.calls[0][0].feature_flags).toEqual([
            requireAuthentication,
        ]);
    });

    it('does not change the flags of an existing project', async () => {
        const user = userEvent.setup();
        renderDialog({
            dialogType: 'edit',
            initialData: {
                id: 7,
                name: 'France survey',
                app_id: 'fr.survey',
                feature_flags: [],
                color: '#1976D2',
            },
        });

        expect(
            await screen.findByDisplayValue('France survey'),
        ).toBeInTheDocument();
        await user.click(screen.getByRole('button', { name: 'Save' }));

        await waitFor(() => {
            expect(saveProject).toHaveBeenCalledTimes(1);
        });
        expect(saveProject.mock.calls[0][0].feature_flags).toEqual([]);
    });
});

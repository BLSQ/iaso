import React, { FunctionComponent } from 'react';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { Instance } from '../../types/instance';
import { makeInstance } from '../SubmissionRail/testUtils';
import { TechnicalDetails } from './TechnicalDetails';
import { useTechnicalRows } from './useTechnicalRows';

const Details: FunctionComponent<{ instance: Instance }> = ({ instance }) => {
    const rows = useTechnicalRows(instance, 'Jean Mbala', false);
    return <TechnicalDetails rows={rows} xmlFileUrl={instance.file_url} />;
};

const renderOpened = async (instance: Instance) => {
    const user = userEvent.setup();
    renderWithThemeAndIntlProvider(<Details instance={instance} />);
    await user.click(screen.getByRole('button', { name: /Technical details/ }));
};

describe('TechnicalDetails', () => {
    it('shows the version of the app the submission was sent with', async () => {
        await renderOpened(makeInstance({ device_app_version: '2.4.1' }));
        expect(screen.getByText('Device App Version')).toBeInTheDocument();
        expect(screen.getByText('2.4.1')).toBeInTheDocument();
    });

    it('offers the XML file for download', async () => {
        await renderOpened(makeInstance());
        expect(
            screen.getByRole('link', { name: 'Download XML' }),
        ).toHaveAttribute('href', '/media/submission.xml');
    });

    it('offers no download without a file', async () => {
        await renderOpened(makeInstance({ file_url: '' }));
        expect(
            screen.queryByRole('link', { name: 'Download XML' }),
        ).not.toBeInTheDocument();
    });

    it('shows when a deleted submission was deleted', async () => {
        await renderOpened(makeInstance({ deleted: true }));
        expect(screen.getByText('Deleted')).toBeInTheDocument();
        expect(screen.queryByText('Last updated')).not.toBeInTheDocument();
    });

    it('shows the last update of a submission', async () => {
        await renderOpened(makeInstance());
        expect(screen.getByText('Last updated')).toBeInTheDocument();
    });
});

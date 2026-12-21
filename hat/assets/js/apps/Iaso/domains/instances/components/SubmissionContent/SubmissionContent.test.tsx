import React from 'react';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../../tests/helpers';
import { SubmissionContent } from './SubmissionContent';
import { formDescriptor, instanceData } from './testUtils';

vi.mock('../SubmissionValue', () => ({
    SubmissionValue: ({
        field,
    }: {
        field: { value: string; label?: string };
    }) => <span data-testid={`value-${field.value}`}>{field.value}</span>,
}));

vi.mock('../InstanceFileContentBasic', () => ({
    default: ({ fileContent }: { fileContent: Record<string, unknown> }) => (
        <div data-testid="basic-content">{JSON.stringify(fileContent)}</div>
    ),
}));

describe('SubmissionContent', () => {
    it('falls back to the basic file content view without a form descriptor', () => {
        renderWithThemeAndIntlProvider(
            <SubmissionContent instanceData={{ foo: 'bar' }} />,
        );
        expect(screen.getByTestId('basic-content')).toHaveTextContent(
            '{"foo":"bar"}',
        );
    });

    it('renders the toolbar and section fields for a form descriptor', () => {
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
            />,
        );
        expect(screen.getByPlaceholderText('Search')).toBeInTheDocument();
        expect(screen.getByText('Show question IDs')).toBeInTheDocument();
        expect(
            screen.getByRole('group', { name: 'Layout density' }),
        ).toBeInTheDocument();
        expect(screen.getByText('Introduction')).toBeInTheDocument();
        expect(screen.getByText('Name')).toBeInTheDocument();
        expect(screen.getByText('Age')).toBeInTheDocument();
        expect(screen.getByTestId('value-Ada')).toBeInTheDocument();
        expect(screen.getByTestId('value-36')).toBeInTheDocument();
    });

    it('filters fields when searching and can clear the query', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
            />,
        );

        await user.type(screen.getByPlaceholderText('Search'), 'Age');

        expect(screen.getByText('Age')).toBeInTheDocument();
        expect(screen.queryByText('Name')).not.toBeInTheDocument();
        expect(screen.getByText(/1 result/i)).toBeInTheDocument();

        await user.click(screen.getByText('Clear search'));
        expect(screen.getByText('Name')).toBeInTheDocument();
        expect(screen.getByText('Age')).toBeInTheDocument();
    });

    it('collapses and expands a section when clicking its header', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
            />,
        );

        const header = screen.getByRole('button', { name: /Introduction/ });
        await user.click(header);
        expect(header).toHaveAttribute('aria-expanded', 'false');
        expect(screen.queryByText('Name')).not.toBeInTheDocument();

        await user.click(header);
        expect(header).toHaveAttribute('aria-expanded', 'true');
        expect(screen.getByText('Name')).toBeInTheDocument();
    });

    it('collapses nested sections by default and expands them on header click', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={{
                    name: 'survey',
                    type: 'survey',
                    children: [
                        {
                            name: 'outer',
                            type: 'group',
                            label: 'Outer',
                            children: [
                                { name: 'top', type: 'text', label: 'Top' },
                                {
                                    name: 'inner',
                                    type: 'group',
                                    label: 'Inner',
                                    children: [
                                        {
                                            name: 'deep',
                                            type: 'text',
                                            label: 'Deep',
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                }}
                instanceData={{ top: 'a', deep: 'b' }}
            />,
        );

        expect(screen.getByText('Top')).toBeInTheDocument();
        const inner = screen.getByRole('button', { name: /Inner/ });
        expect(inner).toHaveAttribute('aria-expanded', 'false');
        expect(screen.queryByText('Deep')).not.toBeInTheDocument();

        await user.click(inner);
        expect(screen.getByText('Deep')).toBeInTheDocument();
    });

    it('shows matches of a collapsed section while searching', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
            />,
        );

        await user.click(screen.getByRole('button', { name: /Introduction/ }));
        await user.type(screen.getByPlaceholderText('Search'), 'Age');

        expect(screen.getByText('Age')).toBeInTheDocument();
    });

    it('shows an empty search state when nothing matches', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
            />,
        );

        await user.type(screen.getByPlaceholderText('Search'), 'zzzz');

        expect(
            screen.getAllByText(/No question name or ID matches "zzzz"/),
        ).not.toHaveLength(0);
    });

    it('toggles question ids', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
            />,
        );

        expect(screen.queryByText('name')).not.toBeInTheDocument();
        await user.click(screen.getByRole('checkbox'));
        expect(screen.getByText('name')).toBeInTheDocument();
        expect(screen.getByText('age')).toBeInTheDocument();
    });

    it('switches to two-column layout', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
            />,
        );

        const twoColumns = screen.getByRole('button', { name: 'Two columns' });
        expect(twoColumns).toHaveAttribute('aria-pressed', 'false');
        await user.click(twoColumns);
        expect(twoColumns).toHaveAttribute('aria-pressed', 'true');
    });

    it('shows only the summary fields until all questions are requested', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
                summaryFields={['NAME']}
            />,
        );
        expect(screen.getByText('Name')).toBeInTheDocument();
        expect(screen.queryByText('Age')).not.toBeInTheDocument();

        await user.click(
            screen.getByLabelText('Show all questions and their identifiers'),
        );
        expect(screen.getByText('Age')).toBeInTheDocument();
    });

    it('searches all the questions, not only the summary fields', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
                summaryFields={['name']}
            />,
        );
        await user.type(screen.getByPlaceholderText('Search'), 'Age');
        expect(screen.getByText('Age')).toBeInTheDocument();
    });

    it('never shows the questions hidden as personal data', async () => {
        const user = userEvent.setup();
        renderWithThemeAndIntlProvider(
            <SubmissionContent
                formDescriptor={formDescriptor}
                instanceData={instanceData}
                hiddenFields={['name']}
            />,
        );
        expect(screen.queryByText('Name')).not.toBeInTheDocument();
        expect(screen.getByText('Age')).toBeInTheDocument();
        await user.click(screen.getByLabelText('Show question IDs'));
        expect(screen.queryByText('Name')).not.toBeInTheDocument();
    });

    describe('calculated fields switch', () => {
        const withCalculated = {
            ...formDescriptor,
            children: [
                ...(formDescriptor.children ?? []),
                {
                    name: 'bmi',
                    type: 'calculate',
                    label: 'Body mass index',
                },
            ],
        };
        const withCalculatedData = { ...instanceData, bmi: '21.4' };

        it('hides the calculated fields on request', async () => {
            const user = userEvent.setup();
            renderWithThemeAndIntlProvider(
                <SubmissionContent
                    formDescriptor={withCalculated}
                    instanceData={withCalculatedData}
                />,
            );
            expect(screen.getByText('Body mass index')).toBeInTheDocument();
            await user.click(screen.getByLabelText('Show calculated fields'));
            expect(
                screen.queryByText('Body mass index'),
            ).not.toBeInTheDocument();
            expect(screen.getByText('Name')).toBeInTheDocument();
        });

        it('offers no switch when the form has no calculated fields', () => {
            renderWithThemeAndIntlProvider(
                <SubmissionContent
                    formDescriptor={formDescriptor}
                    instanceData={instanceData}
                />,
            );
            expect(
                screen.queryByLabelText('Show calculated fields'),
            ).not.toBeInTheDocument();
        });

        it('offers no switch on the summary when its calculated fields are not in the summary', async () => {
            const user = userEvent.setup();
            renderWithThemeAndIntlProvider(
                <SubmissionContent
                    formDescriptor={withCalculated}
                    instanceData={withCalculatedData}
                    summaryFields={['name']}
                />,
            );
            expect(
                screen.queryByLabelText('Show calculated fields'),
            ).not.toBeInTheDocument();

            await user.click(
                screen.getByLabelText(
                    'Show all questions and their identifiers',
                ),
            );
            expect(screen.getByText('Body mass index')).toBeInTheDocument();
            await user.click(screen.getByLabelText('Show calculated fields'));
            expect(
                screen.queryByText('Body mass index'),
            ).not.toBeInTheDocument();
        });

        it('hides the calculated fields that are in the summary', async () => {
            const user = userEvent.setup();
            renderWithThemeAndIntlProvider(
                <SubmissionContent
                    formDescriptor={withCalculated}
                    instanceData={withCalculatedData}
                    summaryFields={['name', 'bmi']}
                />,
            );
            expect(screen.getByText('Body mass index')).toBeInTheDocument();
            await user.click(screen.getByLabelText('Show calculated fields'));
            expect(
                screen.queryByText('Body mass index'),
            ).not.toBeInTheDocument();
            expect(screen.getByText('Name')).toBeInTheDocument();
        });

        it('offers no switch when the calculated fields are hidden as personal data', () => {
            renderWithThemeAndIntlProvider(
                <SubmissionContent
                    formDescriptor={withCalculated}
                    instanceData={withCalculatedData}
                    hiddenFields={['bmi']}
                />,
            );
            expect(
                screen.queryByLabelText('Show calculated fields'),
            ).not.toBeInTheDocument();
        });
    });
});

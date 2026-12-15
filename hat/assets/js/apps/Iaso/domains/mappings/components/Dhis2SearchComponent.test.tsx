import React from 'react';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router-dom';
import {
    afterAll,
    afterEach,
    beforeAll,
    beforeEach,
    describe,
    expect,
    it,
    vi,
} from 'vitest';
import { useCurrentUser } from 'Iaso/utils/usersUtils';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import MESSAGES from '../messages';
import Dhis2Search from './Dhis2SearchComponent';

vi.mock('Iaso/utils/usersUtils', () => ({
    useCurrentUser: vi.fn(),
}));

const DATA_SOURCE_ID = 42;
const DATA_ELEMENTS_URL = `*/api/datasources/${DATA_SOURCE_ID}/dataElements.json`;
const OTHER_SOURCE_ID = 43;
const DATA_SOURCE_NAME = 'Belgium DHIS2';
const SOURCES_LIST_HREF = '/settings/sources/list/name/Belgium%20DHIS2';

const server = setupServer(
    http.get('*/api/datasources/:id/', ({ params }) =>
        HttpResponse.json({
            id: Number(params.id),
            name:
                Number(params.id) === DATA_SOURCE_ID
                    ? DATA_SOURCE_NAME
                    : 'France DHIS2',
        }),
    ),
);

const respondWith = (response: () => Response | Promise<Response>) =>
    server.use(http.get(DATA_ELEMENTS_URL, response));

const searchOn = (dataSourceId: number, onChange = vi.fn()) => (
    <MemoryRouter>
        <Dhis2Search
            dataSourceId={dataSourceId}
            resourceName="dataElements"
            label="Search data element"
            name="dataElement"
            onChange={onChange}
        />
    </MemoryRouter>
);

// DHIS2 answers "unavailable" only once the test calls the returned function
const respondUnavailableLater = () => {
    let answer: () => void = () => {};
    const answered = new Promise<void>(resolve => {
        answer = resolve;
    });
    let requested = false;
    respondWith(async () => {
        requested = true;
        await answered;
        return HttpResponse.json(
            { error: 'DHIS2 is not available', code: 'dhis2_unavailable' },
            { status: 409 },
        );
    });
    return {
        waitForRequest: () => waitFor(() => expect(requested).toBe(true)),
        answer: () => answer(),
    };
};

const answerLate = async (answer: () => void) => {
    answer();
    // let the late response go through fetch and the component's handlers
    await new Promise(resolve => setTimeout(resolve, 100));
};

const renderSearch = () =>
    renderWithThemeAndIntlProvider(searchOn(DATA_SOURCE_ID));

const typeInSearch = (text: string) =>
    fireEvent.change(screen.getByRole('combobox'), {
        target: { value: text },
    });

const pressEnterInSearch = () =>
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Enter' });

describe('Dhis2Search', () => {
    beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
    afterEach(() => server.resetHandlers());
    afterAll(() => server.close());

    beforeEach(() => {
        vi.mocked(useCurrentUser).mockReturnValue({
            permissions: ['iaso_sources'],
        } as any);
    });

    it('selects nothing when Enter is pressed on a search DHIS2 found nothing for', async () => {
        let searched = false;
        respondWith(() => {
            searched = true;
            return HttpResponse.json({
                pager: { page: 1, total: 0, pageSize: 10, pageCount: 0 },
                dataElements: [],
            });
        });
        const onChange = vi.fn();
        renderWithThemeAndIntlProvider(searchOn(DATA_SOURCE_ID, onChange));
        typeInSearch('FTRrcoaog83');
        await waitFor(() => expect(searched).toBe(true));

        pressEnterInSearch();

        // the typed text is no data element: taken as the proposed mapping,
        // it was shown one letter per line
        expect(onChange).toHaveBeenCalledTimes(1);
        expect(onChange).toHaveBeenCalledWith(
            'dataElement',
            null,
            'dataElements',
        );
    });

    it('passes the data element picked in the suggestions', async () => {
        const malaria = { id: 'deMalaria', name: 'Malaria cases' };
        respondWith(() => HttpResponse.json({ dataElements: [malaria] }));
        const onChange = vi.fn();
        renderWithThemeAndIntlProvider(searchOn(DATA_SOURCE_ID, onChange));
        typeInSearch('malaria');

        // the name, code and id searches all answer the same data element
        fireEvent.click((await screen.findAllByText(malaria.name))[0]);

        expect(onChange).toHaveBeenCalledWith(
            'dataElement',
            malaria,
            'dataElements',
        );
    });

    it('explains DHIS2 rejected the credentials and links to the data source', async () => {
        respondWith(() =>
            HttpResponse.json(
                {
                    error: 'DHIS2 credentials are not valid',
                    code: 'dhis2_invalid_credentials',
                },
                { status: 409 },
            ),
        );
        renderSearch();

        typeInSearch('malaria');

        expect(
            await screen.findByText(
                MESSAGES.dhis2InvalidCredentials.defaultMessage,
            ),
        ).toBeInTheDocument();
        expect(
            await screen.findByRole('link', {
                name: MESSAGES.checkDataSource.defaultMessage,
            }),
        ).toHaveAttribute('href', SOURCES_LIST_HREF);
    });

    it('explains no credentials are configured', async () => {
        respondWith(() =>
            HttpResponse.json(
                {
                    error: 'No credentials configured',
                    code: 'dhis2_no_credentials',
                },
                { status: 409 },
            ),
        );
        renderSearch();

        typeInSearch('malaria');

        expect(
            await screen.findByText(MESSAGES.dhis2NoCredentials.defaultMessage),
        ).toBeInTheDocument();
    });

    it('explains DHIS2 is unreachable on an unexpected error page', async () => {
        respondWith(
            () => new HttpResponse('<html>Bad gateway</html>', { status: 502 }),
        );
        renderSearch();

        typeInSearch('malaria');

        expect(
            await screen.findByText(MESSAGES.dhis2Unavailable.defaultMessage),
        ).toBeInTheDocument();
    });

    it('hides the data source link from users who cannot see data sources', async () => {
        vi.mocked(useCurrentUser).mockReturnValue({
            permissions: ['iaso_mappings'],
        } as any);
        respondWith(() =>
            HttpResponse.json(
                { error: 'DHIS2 is not available', code: 'dhis2_unavailable' },
                { status: 409 },
            ),
        );
        renderSearch();

        typeInSearch('malaria');

        expect(
            await screen.findByText(MESSAGES.dhis2Unavailable.defaultMessage),
        ).toBeInTheDocument();
        expect(screen.queryByRole('link')).not.toBeInTheDocument();
    });

    it('clears the message once DHIS2 answers again', async () => {
        respondWith(() =>
            HttpResponse.json(
                { error: 'DHIS2 is not available', code: 'dhis2_unavailable' },
                { status: 409 },
            ),
        );
        renderSearch();
        typeInSearch('malaria');
        await screen.findByText(MESSAGES.dhis2Unavailable.defaultMessage);

        respondWith(() =>
            HttpResponse.json({
                dataElements: [{ id: 'deMalaria', name: 'Malaria cases' }],
            }),
        );
        typeInSearch('malaria cases');

        await waitFor(() =>
            expect(
                screen.queryByText(MESSAGES.dhis2Unavailable.defaultMessage),
            ).not.toBeInTheDocument(),
        );
    });

    it('clears the message when the search is emptied', async () => {
        respondWith(() =>
            HttpResponse.json(
                { error: 'DHIS2 is not available', code: 'dhis2_unavailable' },
                { status: 409 },
            ),
        );
        renderSearch();
        typeInSearch('malaria');
        await screen.findByText(MESSAGES.dhis2Unavailable.defaultMessage);

        typeInSearch('');

        await waitFor(() =>
            expect(
                screen.queryByText(MESSAGES.dhis2Unavailable.defaultMessage),
            ).not.toBeInTheDocument(),
        );
    });

    it('ignores a late answer of the previous data source', async () => {
        const dhis2 = respondUnavailableLater();
        const { rerender } = renderSearch();
        typeInSearch('malaria');
        await dhis2.waitForRequest();

        rerender(searchOn(OTHER_SOURCE_ID));

        await answerLate(dhis2.answer);

        expect(
            screen.queryByText(MESSAGES.dhis2Unavailable.defaultMessage),
        ).not.toBeInTheDocument();
    });

    it('ignores a late answer to a search that was emptied', async () => {
        const dhis2 = respondUnavailableLater();
        renderSearch();
        typeInSearch('malaria');
        await dhis2.waitForRequest();

        typeInSearch('');

        await answerLate(dhis2.answer);

        expect(
            screen.queryByText(MESSAGES.dhis2Unavailable.defaultMessage),
        ).not.toBeInTheDocument();
    });

    it('searches the new data source and forgets the previous error when the data source changes', async () => {
        respondWith(() =>
            HttpResponse.json(
                { error: 'DHIS2 is not available', code: 'dhis2_unavailable' },
                { status: 409 },
            ),
        );
        server.use(
            http.get(
                `*/api/datasources/${OTHER_SOURCE_ID}/dataElements.json`,
                () =>
                    HttpResponse.json(
                        {
                            error: 'DHIS2 credentials are not valid',
                            code: 'dhis2_invalid_credentials',
                        },
                        { status: 409 },
                    ),
            ),
        );
        const { rerender } = renderSearch();
        typeInSearch('malaria');
        await screen.findByText(MESSAGES.dhis2Unavailable.defaultMessage);

        rerender(searchOn(OTHER_SOURCE_ID));

        expect(
            screen.queryByText(MESSAGES.dhis2Unavailable.defaultMessage),
        ).not.toBeInTheDocument();
        typeInSearch('malaria cases');
        expect(
            await screen.findByText(
                MESSAGES.dhis2InvalidCredentials.defaultMessage,
            ),
        ).toBeInTheDocument();
    });
});

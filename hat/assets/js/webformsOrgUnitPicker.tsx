import React from 'react';
import { ThemeProvider } from '@mui/material/styles';
import { theme } from 'bluesquare-components';
import { createRoot } from 'react-dom/client';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from 'react-query';
import translationsConfig from 'IasoModules/translations/configs';
import { OrgUnitTreeviewModal } from './apps/Iaso/domains/orgUnits/components/TreeView/OrgUnitTreeviewModal';
import { OrgUnit } from './apps/Iaso/domains/orgUnits/types/orgUnit';

/*
 * The dashboard's org unit picker (search + drill-down tree) for the ODK web-forms page, which is a Vue app:
 * like supersetSDK.tsx, this entry only exposes a function on `window`. The page calls it for each org unit picker
 * question (an intent group the mobile app fills) with its token-scoped endpoints.
 */

type PickerOptions = {
    // base of the token-scoped endpoints: /api/webforms/<token>/orgunits/
    apiUrl: string;
    label: string;
    allowedTypeIds: number[];
    required: boolean;
    initialSelection?: OrgUnit;
    onChange: (orgUnit: OrgUnit | undefined) => void;
};

declare global {
    interface Window {
        iasoOrgUnitPicker: {
            mount: (element: HTMLElement, options: PickerOptions) => () => void;
        };
    }
}

const messages = translationsConfig as unknown as Record<
    string,
    Record<string, string>
>;
const browserLanguage = navigator.language.slice(0, 2);
const locale = messages[browserLanguage] ? browserLanguage : 'en';

const queryClient = new QueryClient({
    defaultOptions: { queries: { refetchOnWindowFocus: false } },
});

window.iasoOrgUnitPicker = {
    mount: (element, options) => {
        const root = createRoot(element);
        root.render(
            <QueryClientProvider client={queryClient}>
                <IntlProvider
                    locale={locale}
                    messages={messages[locale]}
                    onError={() => undefined}
                >
                    <ThemeProvider theme={theme}>
                        <OrgUnitTreeviewModal
                            titleMessage={options.label}
                            apiUrl={options.apiUrl}
                            allowedTypes={options.allowedTypeIds}
                            required={options.required}
                            clearable={!options.required}
                            initialSelection={options.initialSelection}
                            onConfirm={options.onChange}
                        />
                    </ThemeProvider>
                </IntlProvider>
            </QueryClientProvider>,
        );
        return () => root.unmount();
    },
};

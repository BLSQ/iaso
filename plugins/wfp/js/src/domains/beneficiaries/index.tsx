import React, { FunctionComponent } from 'react';
import { useSafeIntl } from 'bluesquare-components';
import { pick } from 'lodash';
import { MainWrapper } from 'Iaso/components/MainWrapper';
import TopBar from 'Iaso/components/nav/TopBarComponent';
import { PiiRestrictedBanner } from 'Iaso/components/PiiRestrictedBanner';
import { useParamsObject } from 'Iaso/routing/hooks/useParamsObject';
import { BENEFICIARY_FILTER_KEYS } from '../../constants/urls';
import { BeneficiaryFilters } from './components/BeneficiaryFilters';
import { Exports } from './components/Exports';
import { TableList, DEFAULT_PAGE_SIZE } from './components/TableList';
import { BENEFICIARY_PAGES, BeneficiaryPage } from './pages';
import { useGetBeneficiaries } from './requests';
import { Params, Filters } from './types';
import { isDefaultCategories } from './utils';

const styles = { root: { padding: 4 } };

type Props = {
    page: BeneficiaryPage;
};

// "Beneficiary Export" and "Beneficiary Extraction" pages: see `BENEFICIARY_PAGES`
export const Beneficiaries: FunctionComponent<Props> = ({ page }) => {
    const {
        baseUrl,
        title,
        exports,
        withDetails,
        withOutcomeFilters,
        exportsRequirePeriod,
        eligibleOnly,
    } = BENEFICIARY_PAGES[page];
    const params = useParamsObject(baseUrl) as Params;
    const { formatMessage } = useSafeIntl();
    const showEligibleOnly = eligibleOnly && isDefaultCategories(params.category);
    const { data, isFetching } = useGetBeneficiaries({
        pageSize: `${DEFAULT_PAGE_SIZE}`,
        ...params,
        ...(showEligibleOnly && { eligible: 'true' }),
    });
    const searched: Filters = pick(params, BENEFICIARY_FILTER_KEYS);

    return (
        <>
            <TopBar title={formatMessage(title)} displayBackButton={false} />
            <MainWrapper sx={styles.root}>
                <PiiRestrictedBanner sx={{ mb: 2 }} />
                <BeneficiaryFilters
                    baseUrl={baseUrl}
                    params={params}
                    withOutcomeFilters={withOutcomeFilters}
                />
                <Exports
                    kinds={exports}
                    filters={searched}
                    disabled={isFetching}
                    requirePeriod={exportsRequirePeriod}
                />
                <TableList
                    baseUrl={baseUrl}
                    withDetails={withDetails}
                    data={data}
                    loading={isFetching}
                    params={params}
                />
            </MainWrapper>
        </>
    );
};

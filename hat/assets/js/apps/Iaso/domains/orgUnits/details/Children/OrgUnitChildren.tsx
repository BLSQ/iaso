import React, { FunctionComponent, useMemo } from 'react';
import Add from '@mui/icons-material/Add';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import { useSafeIntl } from 'bluesquare-components';
import { baseUrls } from 'Iaso/constants/urls';
import {
    DownloadMenuButton,
    useDownloadOption,
} from '../../../../components/DownloadMenuButton';
import { OU_CHILDREN_PREFIX } from '../../../../constants/urls';
import { useLocale } from '../../../app/contexts/LocaleContext';
import { GroupDropdownOption } from '../../configuration/types';
import { useGetOrgUnitChildren } from '../../hooks/requests/useGetOrgUnitChildren';
import { useParquetDownloadOption } from '../../hooks/useParquetDownloadOption';
import MESSAGES from '../../messages';
import { OrgUnitChildrenFilters } from './OrgUnitChildrenFilters';
import { OrgUnitChildrenTable } from './OrgUnitChildrenTable';
import { useOrgUnitChildrenQueryString } from './useOrgUnitChildrenQueryString';
import { getChildrenParquetUrl } from './utils';

const apiUrl = '/api/orgunits';

type Props = {
    params: any;
    baseUrl: string;
    groups?: GroupDropdownOption[];
};

export const OrgUnitChildren: FunctionComponent<Props> = ({
    params,
    baseUrl,
    groups,
}) => {
    const { formatMessage } = useSafeIntl();
    const { locale } = useLocale();
    // Add deafult value "all" for validation status
    const paramsWithDefaultValue = useMemo(() => {
        const copy = { ...params };
        if (params[`${OU_CHILDREN_PREFIX}Validation_status`] === undefined) {
            copy[`${OU_CHILDREN_PREFIX}Validation_status`] = 'all';
        }
        return copy;
    }, [params]);
    // Generate the queryString here so it can be used for the download urls
    const queryString = useOrgUnitChildrenQueryString(paramsWithDefaultValue);
    const { data, isFetching: loading } = useGetOrgUnitChildren(queryString);
    const csvUrl = `${apiUrl}/?${queryString}&csv=true&lang=${locale}`;
    const xlsxUrl = `${apiUrl}/?${queryString}&xlsx=true&lang=${locale}`;
    const gpkgUrl = `${apiUrl}/?${queryString}&gpkg=true`;
    const downloadOption = useDownloadOption();
    const parquetOption = useParquetDownloadOption(extraFields =>
        getChildrenParquetUrl(queryString, extraFields),
    );

    return (
        <>
            <OrgUnitChildrenFilters
                baseUrl={baseUrl}
                params={paramsWithDefaultValue}
                groups={groups}
            />
            <Box
                mt={2}
                display="inline-flex"
                justifyContent="flex-end"
                style={{ width: '100%' }}
            >
                {Boolean(data?.orgunits?.length) && (
                    <DownloadMenuButton
                        options={[
                            downloadOption('csv', csvUrl),
                            downloadOption('xlsx', xlsxUrl),
                            downloadOption('gpkg', gpkgUrl),
                            parquetOption,
                        ]}
                        disabled={loading}
                    />
                )}
                <Button
                    variant="contained"
                    color="primary"
                    target="_blank"
                    sx={{ ml: theme => theme.spacing(1) }}
                    href={`/dashboard/${baseUrls.orgUnitDetails}/orgUnitId/0/parentOrgUnitId/${params.orgUnitId}`}
                >
                    <Add fontSize="small" />
                    {formatMessage(MESSAGES.addChild)}
                </Button>
            </Box>
            <OrgUnitChildrenTable
                baseUrl={baseUrl}
                params={paramsWithDefaultValue}
                paramsPrefix={OU_CHILDREN_PREFIX}
                data={data}
                loading={loading}
            />
        </>
    );
};

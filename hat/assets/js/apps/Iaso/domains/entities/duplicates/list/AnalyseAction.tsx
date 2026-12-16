import React, { FunctionComponent } from 'react';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import Box from '@mui/material/Box/Box';
import Grid from '@mui/material/Grid/Grid';
import Tooltip from '@mui/material/Tooltip/Tooltip';

import { useSafeIntl } from 'bluesquare-components';
import moment from 'moment';
import MESSAGES from '../messages';
import { Analysis } from '../types';
import { AnalysisTooltipTitle } from './AnalysisTooltipTitle';

type Props = {
    latestAnalysis: Analysis | undefined;
    isFetchingLatestAnalysis: boolean;
};

export const AnalyseAction: FunctionComponent<Props> = ({
    latestAnalysis,
    isFetchingLatestAnalysis,
}) => {
    const { formatMessage } = useSafeIntl();
    // const { data: latestAnalysis, isFetching: isFetchingLatestAnalysis } =
    //     useGetLatestAnalysis();

    // const { mutateAsync: startAnalyse, isLoading: isSaving } =
    //     useStartAnalyse();
    // const handleClick = useCallback(() => {
    //     startAnalyse({
    //         algorithm: latestAnalysis?.algorithm,
    //         entity_type_id: latestAnalysis?.entity_type_id,
    //         fields: latestAnalysis?.fields,
    //         parameters: Object.entries(
    //             latestAnalysis?.parameters as unknown as Parameters,
    //         ).map(([name, value]) => ({ name, value })),
    //     });
    // }, [latestAnalysis, startAnalyse]);
    return (
        <Box minHeight={36} display="flex" width="100%">
            {!latestAnalysis &&
                !isFetchingLatestAnalysis &&
                formatMessage(MESSAGES.noAnalysis)}

            <>
                {latestAnalysis && (
                    <Box mr="auto">
                        <Box display="flex" alignItems="center">
                            <Box display="inline-block" mr={1}>
                                {latestAnalysis.finished_at &&
                                    formatMessage(MESSAGES.latestAnalysis, {
                                        finishedAt: moment(
                                            latestAnalysis.finished_at,
                                        ).format('LTS'),
                                    })}
                                {!latestAnalysis.finished_at &&
                                    formatMessage(MESSAGES.analysisBusy)}
                            </Box>
                            <Tooltip
                                arrow
                                title={
                                    <AnalysisTooltipTitle
                                        analysis={latestAnalysis}
                                    />
                                }
                            >
                                <InfoOutlinedIcon
                                    style={{ cursor: 'pointer' }}
                                />
                            </Tooltip>
                        </Box>
                    </Box>
                )}
                {/* Trypelim-specific:
                    - Disable the ability to manually start the analysis for now
                      until the settings can be adjusted for splink.
                */}

                <Grid container spacing={1} justifyContent="flex-end">
                    {/* {latestAnalysis && (
                        <Grid item>
                            <Box mb={2} mt={2}>
                                <Button
                                    disabled={
                                        !latestAnalysis.finished_at || isSaving
                                    }
                                    variant="contained"
                                    color="primary"
                                    onClick={handleClick}
                                    size="small"
                                >
                                    <Box display="inline-block" mr={1} pt="6px">
                                        <Autorenew fontSize="small" />
                                    </Box>
                                    {formatMessage(MESSAGES.relaunchAnalysis)}
                                </Button>
                            </Box>
                        </Grid>
                    )} */}
                    {/* <Grid item>
                        <Box mb={2} mt={2}>
                            <AnalysisModal iconProps={{}} />
                        </Box>
                    </Grid> */}
                </Grid>
            </>
        </Box>
    );
};

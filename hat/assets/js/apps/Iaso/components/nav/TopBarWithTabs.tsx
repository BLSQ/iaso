import React, { ReactElement } from 'react';

import Grid from '@mui/material/Grid/Grid';
import Tab from '@mui/material/Tab/Tab';
import Tabs from '@mui/material/Tabs/Tabs';
import makeStyles from '@mui/styles/makeStyles/makeStyles';
import { commonStyles } from 'bluesquare-components';
import TopBar from './TopBarComponent';

const useStyles = makeStyles(theme => ({
    ...commonStyles(theme),
}));

export type TopBarTab<T extends string> = {
    value: T;
    label: string;
};

type Props<T extends string> = {
    title: string;
    tabs: TopBarTab<T>[];
    tab: T;
    handleChangeTab: (newTab: T) => void;
    displayBackButton?: boolean;
    goBack?: () => void;
};

export const TopBarWithTabs = <T extends string>({
    title,
    tabs,
    tab,
    handleChangeTab,
    displayBackButton = false,
    goBack,
}: Props<T>): ReactElement => {
    const classes: Record<string, string> = useStyles();
    return (
        <TopBar
            title={title}
            displayBackButton={displayBackButton}
            goBack={goBack}
        >
            {tabs.length > 0 && (
                <Grid container spacing={0}>
                    <Grid xs={10} item>
                        <Tabs
                            textColor="inherit"
                            indicatorColor="secondary"
                            value={tab}
                            classes={{
                                root: classes.tabs,
                            }}
                            onChange={(_, newTab: T) => handleChangeTab(newTab)}
                        >
                            {tabs.map(({ value, label }) => (
                                <Tab
                                    key={value}
                                    value={value}
                                    className={classes.tab}
                                    label={label}
                                />
                            ))}
                        </Tabs>
                    </Grid>
                </Grid>
            )}
        </TopBar>
    );
};

import React, { useCallback, useMemo, useState } from 'react';
import Box from '@mui/material/Box/Box';
import makeStyles from '@mui/styles/makeStyles/makeStyles';
import {
    IntlMessage,
    LoadingSpinner,
    SearchInput,
    Table,
    useSafeIntl,
} from 'bluesquare-components';
import InputComponent, {
    InputComponentType,
} from 'Iaso/components/forms/InputComponent';
import { useFeatureFlagColumns } from '../config';
import MESSAGES from '../messages';
import { FeatureFlag, ProjectFeatureFlag } from '../types/featureFlag';

const styles = theme => ({
    container: {
        '& .MuiTableHead-root': {
            position: 'sticky',
            top: 0,
            zIndex: 10,
        },
        // fixed height, so the dialog keeps its size while filtering
        '& .MuiTableContainer-root': {
            height: '50vh',
            overflow: 'auto',
            border: `1px solid ${theme.palette.border.main}`,
        },
        marginTop: theme.spacing(2),
    },
    noResult: {
        height: '50vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        border: `1px solid ${theme.palette.border.main}`,
    },
});

type Props = {
    featureFlags: FeatureFlag[];
    projectFeatureFlags: ProjectFeatureFlag[];
    onFeatureFlagsChanged: (newValue: ProjectFeatureFlag[]) => void;
    isLoading: boolean;
};

const useStyles = makeStyles(styles);

const featureFlagToProjectFeatureFlag = (
    ff: FeatureFlag,
): ProjectFeatureFlag => {
    const configuration: Record<string, any> = {};
    if (ff.configuration_schema != null) {
        Object.entries(ff.configuration_schema).forEach(([k, conf]) => {
            configuration[k] = conf.default;
        });
    }
    return {
        ...ff,
        configuration,
    };
};

const noop = () => null;

const MESSAGES_BY_KEY: Record<string, IntlMessage | undefined> = MESSAGES;

const toggleInList = (list: string[], item: string): string[] =>
    list.includes(item) ? list.filter(i => i !== item) : [...list, item];

const translateType = (type: string): InputComponentType => {
    switch (type.toLowerCase()) {
        case 'int':
        case 'long':
        case 'double':
        case 'float':
        case 'decimal':
            return 'number';
        case 'url':
        case 'str':
        case 'string':
            return 'text';
        default:
            return 'text';
    }
};

export const featureFlagConfiguration = (
    ff: FeatureFlag,
    onFeatureFlagChanged: (changed: ProjectFeatureFlag) => void,
    pff?: ProjectFeatureFlag,
) => {
    if (ff.configuration_schema == null) {
        return null;
    }
    const onConfigurationChanged = (key: string, value: any) => {
        let f: ProjectFeatureFlag;
        if (pff != null) {
            f = pff;
        } else {
            f = featureFlagToProjectFeatureFlag(ff);
        }
        onFeatureFlagChanged({
            ...f,
            configuration: { ...(f.configuration || {}), [key]: value },
        });
    };
    return (
        <div key={`${ff.code}_configurations`} id={`${ff.code}_configurations`}>
            {Object.entries(ff.configuration_schema).map(([confKey, conf]) => {
                return (
                    <>
                        <InputComponent
                            keyValue={confKey}
                            key={`${ff.code}_${confKey}`}
                            onChange={(key, value) =>
                                onConfigurationChanged(key, value)
                            }
                            value={
                                pff?.configuration?.[confKey] ?? conf.default
                            }
                            type={translateType(conf.type)}
                            labelString={`${confKey} (${conf.type})`}
                            required
                        />
                        <p style={{ fontStyle: 'italic' }}>
                            {conf.description}
                        </p>
                    </>
                );
            })}
        </div>
    );
};

export const FeatureFlagsSwitches: React.FunctionComponent<Props> = ({
    featureFlags,
    projectFeatureFlags,
    onFeatureFlagsChanged,
    isLoading,
}) => {
    const classes = useStyles();
    const setFeatureFlag = useCallback(
        (featureFlag: FeatureFlag, isChecked: boolean) => {
            const newFeatureFlags = [...projectFeatureFlags];
            if (!isChecked) {
                const permIndex = newFeatureFlags.findIndex(item => {
                    return item.id === featureFlag.id;
                });
                newFeatureFlags.splice(permIndex, 1);
            } else {
                newFeatureFlags.push(
                    featureFlagToProjectFeatureFlag(featureFlag),
                );
            }
            onFeatureFlagsChanged(newFeatureFlags);
        },
        [projectFeatureFlags, onFeatureFlagsChanged],
    );

    const { formatMessage } = useSafeIntl();
    const [search, setSearch] = useState<string>('');
    const searchText = search.trim().toLowerCase();
    const [visibleFeatureGroups, setVisibleFeatureGroups] = useState<string[]>(
        [],
    );
    // While searching, the matching groups are open; these are the ones closed by hand.
    const [groupsClosedWhileSearching, setGroupsClosedWhileSearching] =
        useState<string[]>([]);

    const handleSearchChange = useCallback((value: string) => {
        setSearch(value);
        setGroupsClosedWhileSearching([]);
    }, []);

    const toggleFeatureGroup = useCallback(
        (group: string) => {
            if (searchText) {
                setGroupsClosedWhileSearching(groups =>
                    toggleInList(groups, group),
                );
            } else {
                setVisibleFeatureGroups(groups => toggleInList(groups, group));
            }
        },
        [searchText],
    );

    const matchingFeatureFlags = useMemo(() => {
        if (!searchText) return featureFlags;
        // the name is already translated by the project dialog
        const categoryLabel = (category: string) => {
            const message = MESSAGES_BY_KEY[`featureFlag_${category}`];
            return message ? formatMessage(message) : '';
        };
        return featureFlags.filter(featureFlag =>
            [
                featureFlag.name,
                featureFlag.code,
                categoryLabel(featureFlag.category),
            ].some(text => text?.toLowerCase().includes(searchText)),
        );
    }, [featureFlags, searchText, formatMessage]);

    const columns = useFeatureFlagColumns(
        setFeatureFlag,
        toggleFeatureGroup,
        projectFeatureFlags,
    );

    const featureFlagsData = useMemo(() => {
        const groupRows: string[] = [];
        return matchingFeatureFlags.reduce((acc, f) => {
            const isGroupCollapsed = searchText
                ? groupsClosedWhileSearching.includes(f.category)
                : !visibleFeatureGroups.includes(f.category);
            if (!groupRows.includes(f.category)) {
                acc.push({
                    code: f.category,
                    group: true,
                    collapsed: isGroupCollapsed,
                });

                groupRows.push(f.category);
            }

            if (!isGroupCollapsed) {
                acc.push(f);
            }

            return acc;
        }, [] as any[]);
    }, [
        matchingFeatureFlags,
        searchText,
        groupsClosedWhileSearching,
        visibleFeatureGroups,
    ]);
    const expanded = useMemo(() => {
        const expandedFf = {};
        featureFlags.forEach(featureFlag => {
            expandedFf[featureFlag.code] =
                featureFlag.configuration_schema != null &&
                projectFeatureFlags.find(
                    pff => pff.code === featureFlag.code,
                ) != null;
        });
        return expandedFf;
    }, [featureFlags, projectFeatureFlags]);

    return (
        <Box className={classes.container}>
            {isLoading && <LoadingSpinner />}
            <Box mb={2}>
                <SearchInput
                    keyValue="featureFlagsSearch"
                    label={formatMessage(MESSAGES.search)}
                    value={search}
                    onChange={handleSearchChange}
                    onEnterPressed={noop}
                    clearable
                />
            </Box>
            {!isLoading && featureFlagsData.length === 0 ? (
                <Box className={classes.noResult}>
                    {formatMessage(MESSAGES.noResult)}
                </Box>
            ) : (
                <Table
                    columns={columns}
                    data={featureFlagsData}
                    expanded={expanded}
                    getObjectId={ff => ff.code}
                    showPagination={false}
                    countOnTop={false}
                    marginTop={false}
                    marginBottom={false}
                    extraProps={{
                        columns,
                        SubComponent: (ff: FeatureFlag) => {
                            const pff = projectFeatureFlags.find(
                                f => f.id === ff.id,
                            );
                            return featureFlagConfiguration(
                                ff,
                                changed => {
                                    onFeatureFlagsChanged(
                                        projectFeatureFlags.map(existing => {
                                            if (existing.id === changed.id) {
                                                return changed;
                                            }
                                            return existing;
                                        }),
                                    );
                                },
                                pff,
                            );
                        },
                    }}
                    elevation={0}
                />
            )}
        </Box>
    );
};

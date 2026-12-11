import React, {
    FunctionComponent,
    useCallback,
    useMemo,
    useState,
} from 'react';
import ClearIcon from '@mui/icons-material/Clear';
import SearchIcon from '@mui/icons-material/Search';
import TableRowsIcon from '@mui/icons-material/TableRows';
import TranslateIcon from '@mui/icons-material/Translate';
import ViewColumnIcon from '@mui/icons-material/ViewColumn';
import Box from '@mui/material/Box/Box';
import Button from '@mui/material/Button/Button';
import FormControlLabel from '@mui/material/FormControlLabel/FormControlLabel';
import IconButton from '@mui/material/IconButton/IconButton';
import InputAdornment from '@mui/material/InputAdornment/InputAdornment';
import MenuItem from '@mui/material/MenuItem/MenuItem';
import Paper from '@mui/material/Paper/Paper';
import Switch from '@mui/material/Switch/Switch';
import TextField from '@mui/material/TextField/TextField';
import ToggleButton from '@mui/material/ToggleButton/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip/Tooltip';
import Typography from '@mui/material/Typography/Typography';
import { ErrorBoundary, useSafeIntl } from 'bluesquare-components';
import { numericValues } from 'Iaso/domains/instances/utils/intl';
import { SxStyles } from 'Iaso/types/general';
import { useLocale } from '../../../app/contexts/LocaleContext';
import MESSAGES from '../../messages';
import { getFormLanguages, pickDefaultLanguage } from '../../utils/questions';
import InstanceFileContentBasic from '../InstanceFileContentBasic';
import { Descriptor } from '../InstanceFileContentRich';
import { SubmissionTreeSection } from './SubmissionTreeSection';
import {
    hasCalculatedFields,
    keepSummaryFields,
    removeCalculatedFields,
    removeHiddenFields,
    useFilteredSubmissionTree,
    useSubmissionTree,
} from './useSubmissionSections';

const styles: SxStyles = {
    toolbar: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        gap: 1.5,
        px: 2.75,
        py: 1,
        // muted "chrome" strip so these display controls read as
        // distinct from the answers below, not as the first field
        backgroundColor: 'grey.100',
        borderBottom: 1,
        borderColor: 'divider',
    },
    searchField: {
        flexGrow: 1,
        minWidth: 240,
        maxWidth: 480,
        backgroundColor: 'background.paper',
    },
    languageField: {
        minWidth: 160,
        backgroundColor: 'background.paper',
        // subdued so this reads as a display control,
        // not something demanding attention
        '& .MuiInputBase-input': {
            color: 'text.secondary',
        },
    },
    languageControls: {
        display: 'flex',
        alignItems: 'center',
        gap: 1.75,
        flexWrap: 'wrap',
    },
    languageIcon: {
        color: 'text.secondary',
    },
    showQuestionIdsLabel: {
        color: 'text.secondary',
    },
    searchResults: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 1.5,
        px: 2.75,
        py: 1.4,
        backgroundColor: 'action.hover',
        borderBottom: 1,
        borderColor: 'divider',
    },
    noResults: {
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: 1.25,
        py: 6.75,
        px: 2.75,
        textAlign: 'center',
        color: 'text.secondary',
    },
    noResultsIcon: {
        fontSize: 40,
        color: 'text.disabled',
    },
};
const NO_FILES: string[] = [];

type Props = {
    formDescriptor?: Descriptor;
    instanceData?: Record<string, any>;
    files?: string[];
    showNote?: boolean;
    /**
     * Questions shown by default (`Form.summary_fields`). When set, the other
     * questions are shown with the "show all questions" toggle, or when searching.
     */
    summaryFields?: string[] | null;
    /** Questions withheld by the server because they contain personal data */
    hiddenFields?: string[];
};

export const SubmissionContent: FunctionComponent<Props> = ({
    formDescriptor,
    instanceData,
    files = NO_FILES,
    showNote = true,
    summaryFields,
    hiddenFields,
}) => {
    const { formatMessage } = useSafeIntl();
    const { locale: uiLocale } = useLocale();
    const [query, setQuery] = useState('');
    const [showQuestionIds, setShowQuestionIds] = useState(false);
    const [showCalculated, setShowCalculated] = useState(true);
    const [twoColumns, setTwoColumns] = useState(false);
    const [toggledKeys, setToggledKeys] = useState<Set<string>>(
        () => new Set(),
    );

    // the languages the form offers, and the one currently displayed. Defaults
    // to the user's UI locale when the form provides it, else the form's own
    // default language. Undefined leaves useSubmissionTree on the UI locale.
    const languages = useMemo(
        () => getFormLanguages(formDescriptor),
        [formDescriptor],
    );
    const [language, setLanguage] = useState<string | undefined>(() =>
        pickDefaultLanguage(
            languages,
            uiLocale,
            formDescriptor?.default_language,
        ),
    );

    const tree = useSubmissionTree(
        formDescriptor,
        instanceData,
        showNote,
        language,
    );
    const isSearching = Boolean(query.trim());
    const hasSummary = Boolean(summaryFields?.length);
    // the toggle reveals the questions hidden from the summary, and searching
    // looks into all questions
    const scopedTree = useMemo(() => {
        const withoutHidden = removeHiddenFields(tree, hiddenFields ?? []);
        return hasSummary && !showQuestionIds && !isSearching
            ? keepSummaryFields(withoutHidden, summaryFields ?? [])
            : withoutHidden;
    }, [
        hasSummary,
        showQuestionIds,
        isSearching,
        tree,
        summaryFields,
        hiddenFields,
    ]);

    const showsCalculatedFields = useMemo(
        () => hasCalculatedFields(scopedTree),
        [scopedTree],
    );
    const visibleTree = useMemo(
        () =>
            showCalculated ? scopedTree : removeCalculatedFields(scopedTree),
        [scopedTree, showCalculated],
    );
    const { tree: shownTree, matchCount } = useFilteredSubmissionTree(
        visibleTree,
        query,
    );

    const toggleSection = useCallback((key: string) => {
        setToggledKeys(previous => {
            const next = new Set(previous);
            if (next.has(key)) {
                next.delete(key);
            } else {
                next.add(key);
            }
            return next;
        });
    }, []);

    // without a form descriptor there is nothing to group or search on, so fall
    // back to the flat key/value rendering
    if (!formDescriptor) {
        return (
            <Paper elevation={0} variant="outlined">
                <ErrorBoundary>
                    <InstanceFileContentBasic
                        fileContent={instanceData ?? {}}
                    />
                </ErrorBoundary>
            </Paper>
        );
    }

    return (
        <Paper elevation={0} variant="outlined">
            <Box sx={styles.toolbar}>
                <TextField
                    size="small"
                    value={query}
                    onChange={event => setQuery(event.target.value)}
                    onKeyDown={event => {
                        if (event.key === 'Escape') setQuery('');
                    }}
                    placeholder={formatMessage(MESSAGES.searchQuestions)}
                    sx={styles.searchField}
                    InputProps={{
                        startAdornment: (
                            <InputAdornment position="start">
                                <SearchIcon
                                    fontSize="small"
                                    color={isSearching ? 'primary' : 'disabled'}
                                />
                            </InputAdornment>
                        ),
                        endAdornment: isSearching ? (
                            <InputAdornment position="end">
                                <IconButton
                                    size="small"
                                    onClick={() => setQuery('')}
                                    aria-label={formatMessage(
                                        MESSAGES.clearSearch,
                                    )}
                                >
                                    <ClearIcon fontSize="small" />
                                </IconButton>
                            </InputAdornment>
                        ) : undefined,
                    }}
                />
                <Box sx={styles.languageControls}>
                    {languages.length > 1 && (
                        <TextField
                            select
                            size="small"
                            value={language ?? ''}
                            onChange={event => setLanguage(event.target.value)}
                            aria-label={formatMessage(
                                MESSAGES.questionLanguage,
                            )}
                            sx={styles.languageField}
                            InputProps={{
                                startAdornment: (
                                    <InputAdornment position="start">
                                        <Tooltip
                                            title={formatMessage(
                                                MESSAGES.questionLanguage,
                                            )}
                                        >
                                            <TranslateIcon
                                                fontSize="small"
                                                sx={styles.languageIcon}
                                            />
                                        </Tooltip>
                                    </InputAdornment>
                                ),
                            }}
                        >
                            {languages.map(lang => (
                                <MenuItem key={lang} value={lang}>
                                    {lang === 'default'
                                        ? formatMessage(
                                              MESSAGES.defaultLanguage,
                                          )
                                        : lang}
                                </MenuItem>
                            ))}
                        </TextField>
                    )}
                    <FormControlLabel
                        control={
                            <Switch
                                size="small"
                                checked={showQuestionIds}
                                onChange={event =>
                                    setShowQuestionIds(event.target.checked)
                                }
                            />
                        }
                        label={
                            <Typography
                                variant="body2"
                                sx={styles.showQuestionIdsLabel}
                            >
                                {formatMessage(
                                    hasSummary
                                        ? MESSAGES.showAllQuestions
                                        : MESSAGES.showQuestionIds,
                                )}
                            </Typography>
                        }
                    />
                    {showsCalculatedFields && (
                        <FormControlLabel
                            control={
                                <Switch
                                    size="small"
                                    checked={showCalculated}
                                    onChange={event =>
                                        setShowCalculated(event.target.checked)
                                    }
                                />
                            }
                            label={
                                <Typography
                                    variant="body2"
                                    sx={styles.showQuestionIdsLabel}
                                >
                                    {formatMessage(
                                        MESSAGES.showCalculatedFields,
                                    )}
                                </Typography>
                            }
                        />
                    )}
                    <ToggleButtonGroup
                        size="small"
                        exclusive
                        value={twoColumns ? 'two' : 'one'}
                        onChange={(_event, value) => {
                            if (value) setTwoColumns(value === 'two');
                        }}
                        aria-label={formatMessage(MESSAGES.layoutDensity)}
                    >
                        <ToggleButton
                            value="one"
                            aria-label={formatMessage(MESSAGES.oneColumn)}
                        >
                            <Tooltip title={formatMessage(MESSAGES.oneColumn)}>
                                <TableRowsIcon fontSize="small" />
                            </Tooltip>
                        </ToggleButton>
                        <ToggleButton
                            value="two"
                            aria-label={formatMessage(MESSAGES.twoColumns)}
                        >
                            <Tooltip title={formatMessage(MESSAGES.twoColumns)}>
                                <ViewColumnIcon fontSize="small" />
                            </Tooltip>
                        </ToggleButton>
                    </ToggleButtonGroup>
                </Box>
            </Box>
            {isSearching && (
                <Box sx={styles.searchResults}>
                    <Typography variant="body2" color="primary">
                        {matchCount > 0
                            ? formatMessage(MESSAGES.searchResultsCount, {
                                  ...numericValues({ count: matchCount }),
                                  query: query.trim(),
                              })
                            : formatMessage(MESSAGES.noQuestionsMatch, {
                                  query: query.trim(),
                              })}
                    </Typography>
                    <Button size="small" onClick={() => setQuery('')}>
                        {formatMessage(MESSAGES.clearSearch)}
                    </Button>
                </Box>
            )}
            <ErrorBoundary>
                {shownTree && (
                    <SubmissionTreeSection
                        section={shownTree}
                        files={files}
                        query={query}
                        isSearching={isSearching}
                        showQuestionIds={showQuestionIds}
                        twoColumns={twoColumns}
                        toggledKeys={toggledKeys}
                        onToggle={toggleSection}
                    />
                )}
            </ErrorBoundary>
            {isSearching && matchCount === 0 && (
                <Box sx={styles.noResults}>
                    <SearchIcon sx={styles.noResultsIcon} />
                    <Typography variant="body2">
                        {formatMessage(MESSAGES.noQuestionsMatch, {
                            query: query.trim(),
                        })}
                    </Typography>
                </Box>
            )}
        </Paper>
    );
};

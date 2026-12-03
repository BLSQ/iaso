import React, { FunctionComponent, useCallback, useMemo } from 'react';
import { FiltersPanel, useRedirectTo } from 'bluesquare-components';
import type {
    FilterFieldDescriptor,
    FilterValues,
} from 'bluesquare-components';
import { baseUrls } from '../../../constants/urls';
import MESSAGES from '../messages';
import { ProjectsParams } from '../types/project';

type Props = {
    params: ProjectsParams;
};

const fields: FilterFieldDescriptor[] = [
    {
        key: 'search',
        label: MESSAGES.search,
        type: 'search',
    },
];

export const ProjectsFilters: FunctionComponent<Props> = ({ params }) => {
    const redirectTo = useRedirectTo();

    const values: FilterValues = useMemo(
        () => ({ search: params.search }),
        [params.search],
    );

    const handleApply = useCallback(
        (next: FilterValues) => {
            redirectTo(baseUrls.projects, {
                ...params,
                page: '1',
                search: next.search || undefined,
            });
        },
        [params, redirectTo],
    );

    return (
        <FiltersPanel fields={fields} values={values} onApply={handleApply} />
    );
};

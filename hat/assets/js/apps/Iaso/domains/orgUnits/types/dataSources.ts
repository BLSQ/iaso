import { PaginationType } from 'bluesquare-components';

export type Version = {
    number: number;
    description?: string;
    id: number;
    created_at: number;
    updated_at: number;
    org_units_count: number;
    is_default?: boolean;
    data_source?: number;
    data_source_name?: string;
};

export type Project = {
    id: number;
    name: string;
    app_id: string;
};

export type Credentials = {
    id: number;
    name: string;
    login: string;
    url: string;
    is_valid: boolean;
};

export type DataSource = {
    id: number;
    name: string;
    read_only: string | null;
    description: string;
    created_at: string;
    updated_at: string;
    versions: Version[];
    url: string;
    projects: Project[];
    default_version?: Version;
    credentials?: Credentials;
    color?: string;
};

/**
 * Light data source for the source / version dropdowns (org units search, change requests, stock items),
 * from `/api/datasources/?fields=id,name,versions,default_version`.
 *
 * Differences with `DataSource` (`/api/datasources/` without `fields`):
 * - only `id`, `name`, `versions` and `default_version`: no `credentials`, `url`, `projects`,
 *   `description`, `read_only`, dates or `tree_config_status_fields`;
 * - versions typed with `id` and `number` only: the API still sends the other version keys, but
 *   `org_units_count` is null (not counted, that is what makes the request fast);
 * - `default_version` is `null` when the source has none (optional in `DataSource`).
 */
export type VersionLight = Pick<Version, 'id' | 'number'>;

export type DataSourceLight = {
    id: number;
    name: string;
    versions: VersionLight[];
    default_version: VersionLight | null;
};

export type DataSourcesLightApi = {
    sources: DataSourceLight[];
};

export interface PaginatedDataSources extends PaginationType {
    sources: DataSources;
}
export type DataSources = DataSource[];

export type DataSourcesApi = {
    sources: DataSources;
};

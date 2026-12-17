import {
    mutationInvalidates as validationWorkflowsMutationInvalidates,
} from './hat/assets/js/orval/apiConfiguration/validationWorkflows/configuration';
import {
    createSchemaTransformer,
    normalizeSchema,
} from './hat/assets/js/orval/transformer/fakerTransformer';
import {
    mutationInvalidates as accountsMutationInvalidates,
} from './hat/assets/js/orval/apiConfiguration/accounts/configuration';
import { mutationInvalidates as assignmentsMutationInvalidates } from './hat/assets/js/orval/apiConfiguration/assignments/configuration';
import { mutationInvalidates as missionsMutationInvalidates } from './hat/assets/js/orval/apiConfiguration/missions/configuration';
import { mutationInvalidates as planningConfigsMutationInvalidates } from './hat/assets/js/orval/apiConfiguration/planningConfigs/configuration';
import { mutationInvalidates as planningMutationInvalidates } from './hat/assets/js/orval/apiConfiguration/plannings/configuration';
import { mutationInvalidates as reportsMutationInvalidates } from './hat/assets/js/orval/apiConfiguration/reports/configuration';
import { mutationInvalidates as teamsMutationInvalidates } from './hat/assets/js/orval/apiConfiguration/teams/configuration';
import { getPluginProjectDescriptors, PluginProjectDescriptor } from './hat/assets/js/orval/plugins/pluginProjects';

import path from 'path';

require('dotenv').config();

type BuildUrlProps = {
    protocol: "http" | "https",
    hostname: string;
    port?: string;
}

function buildUrl({ protocol, hostname, port}: {
    protocol: "http" | "https",
    hostname: string;
    port?: string;
}): string {
    if (!['http', 'https'].includes(protocol)) {
        throw new Error(`Unsupported protocol: ${protocol}`);
    }

    let url = new URL(`${protocol}://${hostname}`);

    if (port){
        url.port = port;
    }

    return url.toString();
}


const ORVAL_TARGET = buildUrl({
    protocol: process.env?.ORVAL_TARGET_URL_PROTOCOL as BuildUrlProps["protocol"] || "http",
    hostname: process.env.ORVAL_TARGET_URL_DOMAIN || "localhost",
    port: process.env.ORVAL_TARGET_URL_PORT
})
const ORVAL_TARGET_FILE = process.env?.ORVAL_TARGET_FILE;
const ORVAL_TARGET_SWAGGER_URL = new URL('/swagger/?format=json', ORVAL_TARGET).toString();
const ORVAL_HELPERS_DIR = path.resolve(__dirname, 'hat/assets/js/orval/');

const createConfig = (
    project: string,
    tags: string[] | RegExp[],
    mutationInvalidates?: any[],
    schemas?: string[] | RegExp[],
    workspace: string = `./hat/assets/js/apps/Iaso/api/${project}`,
    clean: boolean = true,
) => {
    return {
        input: {
            target: ORVAL_TARGET_FILE ? ORVAL_TARGET_FILE : ORVAL_TARGET_SWAGGER_URL,
            filters: {
                tags: tags,
                ...(schemas ? { schemas: schemas } : {}),
            },
            parserOptions: {
                headers: [
                    {
                        domains: [
                            process.env.ORVAL_TARGET_URL_DOMAIN ||
                            'localhost',
                        ],
                        headers: {
                            Authorization: `Bearer ${process.env.API_TOKEN}`,
                            Accept: 'application/json',
                        },
                    },
                ],
            },
            override: {
                transformer: createSchemaTransformer(normalizeSchema),
            },
        },

        output: {
            mode: 'tags-split',
            client: 'react-query',
            clean,
            baseUrl: {
                runtime: 'process.env.ORVAL_API_BASE_URL',
            },
            workspace,
            override: {
                // operations: OperationConfig.operations,
                requestOptions: {
                    credentials: 'same-origin',
                },
                query: {
                    version: 3,
                    // version: 5,
                    runtimeValidation: true,
                    shouldSplitQueryKey: true,
                    useOperationIdAsQueryKey: true,
                    useInvalidate: true,
                    mutationInvalidates: mutationInvalidates ?? [],
                    queryOptions: {
                        path: path.join(ORVAL_HELPERS_DIR, 'mutator/custom-query-options.ts'),
                        name: 'getCustomQueryOptions',
                    },
                    mutationOptions: {
                        path: path.join(ORVAL_HELPERS_DIR, 'mutator/custom-mutation-options.ts'),
                        name: 'useCustomMutationOptions',
                        optionalQueryClient: true,
                    },
                },
                fetch: {
                    includeHttpResponseReturnType: false,
                },
                mutator: {
                    path: path.join(ORVAL_HELPERS_DIR, 'client/custom-fetch.ts'),
                    name: 'customFetchInstance',
                    runtimeValidation: true,
                },
                zod: {
                    strict: {
                        response: true,
                        query: true,
                        param: true,
                        header: true,
                        body: true,
                    },
                },
            },
            mock: {
                generators: [{
                    type: 'msw',
                    preferredContentType: 'application/json',
                    delay: () =>
                        process.env?.MSW_DELAY
                            ? parseInt(process.env.MSW_DELAY)
                            : 0,
                    delayFunctionLazyExecute: true,
                    arrayMin: 1,
                }],
            },
            target: './endpoints',
            schemas: {
                type: 'zod',
                path: './models',
            },
        },

        hooks: {
            afterAllFilesWrite: ['eslint --cache --fix'],
        },
    };
};

const loadPluginProjects = () => {
    const projects = {};
    getPluginProjectDescriptors({
        rootDir: __dirname,
        targetFile: ORVAL_TARGET_FILE,
        targetUrl: ORVAL_TARGET_SWAGGER_URL,
    }).forEach((d: PluginProjectDescriptor) => {
        projects[d.project] = createConfig(
            d.project,
            d.tags,
            d.mutationInvalidates,
            d.schemas,
            d.workspace,
            false,
        );
    });
    return projects;
};

module.exports = {
    accounts: createConfig(
        'accounts',
        ['Account'],
        accountsMutationInvalidates,
    ),
    accountFeatureFlags: createConfig('accountFeatureFlags', [
        'Account feature flags',
    ]),
    apiImports: createConfig('apiImports', ['API import']),
    applyStockRules: createConfig('applyStockRules', ['Apply stock rules']),
    assignments: createConfig(
        'assignments',
        ['Assignments'],
        assignmentsMutationInvalidates,
    ),
    instanceDiff: createConfig('instanceDiff', ['Submission diff']),
    missions: createConfig('missions', ['Missions'], missionsMutationInvalidates),
    modules: createConfig('modules', ['Modules']),
    plannings: createConfig('plannings', ['Plannings'], planningMutationInvalidates),
    planningConfigs: createConfig("planningConfigs", ['Planning configs'], planningConfigsMutationInvalidates),
    reports: createConfig('reports', ['Reports'], reportsMutationInvalidates),
    teams: createConfig('teams', ['Teams'], teamsMutationInvalidates),
    validationWorkflows: createConfig(
        'validationWorkflows',
        ['Validation workflows'],
        validationWorkflowsMutationInvalidates,
    ),
    ...loadPluginProjects(),
};

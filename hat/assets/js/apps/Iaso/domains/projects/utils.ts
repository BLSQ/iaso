import { FeatureFlag } from './types/featureFlag';

export const NEW_PROJECT_DEFAULT_FEATURE_FLAG_CODES = [
    'REQUIRE_AUTHENTICATION',
    'MOBILE_SYNCHRONIZE_WITH_ZIP',
];

export const defaultNewProjectFeatureFlags = (
    featureFlags: FeatureFlag[],
): FeatureFlag[] =>
    featureFlags.filter(featureFlag =>
        NEW_PROJECT_DEFAULT_FEATURE_FLAG_CODES.includes(featureFlag.code),
    );

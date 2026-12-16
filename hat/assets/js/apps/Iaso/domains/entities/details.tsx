import React, { FunctionComponent, useMemo, useState } from 'react';
import AddIcon from '@mui/icons-material/Add';
import Alert from '@mui/material/Alert/Alert';
import Box from '@mui/material/Box/Box';
import Divider from '@mui/material/Divider/Divider';
import Grid from '@mui/material/Grid/Grid';
import makeStyles from '@mui/styles/makeStyles/makeStyles';
import {
    commonStyles,
    IconButton,
    LoadingSpinner,
    useGoBack,
    useSafeIntl,
} from 'bluesquare-components';
import { PiiRestrictedBanner } from 'Iaso/components/PiiRestrictedBanner';
import TopBar from '../../components/nav/TopBarComponent';
import WidgetPaper from '../../components/papers/WidgetPaperComponent';
import { TableWithDeepLink } from '../../components/tables/TableWithDeepLink';
import { baseUrls } from '../../constants/urls';
import { useFindCustomComponent } from '../../plugins/hooks/customComponents';
import { useParamsObject } from '../../routing/hooks/useParamsObject';
import { EntityRestoreButton } from './components/EntityActions';
import { EntityBaseInfo } from './components/EntityBaseInfo';
import { useEntitiesDetailsColumns } from './config';
import { useGetEntity, useGetSubmissions } from './hooks/requests';
import { useGetEntityFields } from './hooks/useGetEntityFields';
import MESSAGES from './messages';
import { Entity } from './types/entity';

const useStyles = makeStyles(theme => ({
    ...commonStyles(theme),
    titleRow: { fontWeight: 'bold' },
    fullWidth: { width: '100%', height: 'auto' },
}));

export const Details: FunctionComponent = () => {
    const params = useParamsObject(baseUrls.entityDetails);
    const CreateSubmissionDialog = useFindCustomComponent(
        'entities.create_submission_dialog',
    );
    const TrypelimEntityDetails = useFindCustomComponent(
        'entities.details.info_extra',
    );
    const goBack = useGoBack(baseUrls.entities);
    const classes: Record<string, string> = useStyles();
    const { entityId } = params;
    const { formatMessage } = useSafeIntl();
    const [isCreateSubmissionModalOpen, setIsCreateSubmissionModalOpen] =
        useState(false);

    const {
        data: entity,
    }: {
        data?: Entity;
    } = useGetEntity(entityId as string);
    const { isLoading: isLoadingEntityFields, fields: entityFields } =
        useGetEntityFields(entity);

    const columns = useEntitiesDetailsColumns([]);

    const { data, isLoading: isLoadingSubmissions } = useGetSubmissions(
        params,
        parseInt(entityId as string, 10),
    );

    const duplicates = useMemo(() => {
        return entity?.duplicates ?? [];
    }, [entity]);

    const duplicateUrl =
        duplicates.length === 1
            ? `/${baseUrls.entityDuplicateDetails}/entities/${entityId},${duplicates[0]}/`
            : `/${baseUrls.entityDuplicates}/order/id/pageSize/50/page/1/entity_id/${entityId}/`;

    const isLoading = !entity || isLoadingEntityFields || isLoadingSubmissions;

    return (
        <>
            <TopBar
                title={formatMessage(MESSAGES.entity)}
                displayBackButton
                goBack={goBack}
            />
            {isLoading && <LoadingSpinner />}
            {!isLoading && (
                <Box className={`${classes.containerFullHeightNoTabPadded}`}>
                    <PiiRestrictedBanner sx={{ mb: 2 }} />
                    {entity.deleted_at && (
                        <Alert
                            severity="warning"
                            sx={{ mb: 2 }}
                            data-testid="entity-deleted-alert"
                            action={<EntityRestoreButton entity={entity} />}
                        >
                            {formatMessage(MESSAGES.deletedEntity)}
                        </Alert>
                    )}
                    <Grid container spacing={2} alignItems="flex-start">
                        <Grid item xs={12} md={4}>
                            <EntityBaseInfo
                                entity={entity}
                                fields={entityFields}
                                hasDuplicates={
                                    !entity.deleted_at && duplicates.length > 0
                                }
                                duplicateUrl={duplicateUrl}
                                withActionsMenu
                                onDeleted={goBack}
                            />
                            {TrypelimEntityDetails && (
                                <TrypelimEntityDetails
                                    entityId={entityId as string}
                                />
                            )}
                        </Grid>

                        <Grid item xs={12} md={8}>
                            <WidgetPaper
                                className={classes.fullWidth}
                                title={formatMessage(MESSAGES.submissions)}
                                IconButton={IconButton}
                                iconButtonProps={{
                                    overrideIcon: AddIcon,
                                    tooltipMessage: MESSAGES.createSubmission,
                                    onClick: () =>
                                        setIsCreateSubmissionModalOpen(true),
                                }}
                            >
                                <Divider />
                                <TableWithDeepLink
                                    marginTop={false}
                                    marginBottom={false}
                                    countOnTop={false}
                                    elevation={0}
                                    baseUrl={baseUrls.entityDetails}
                                    data={data?.instances ?? []}
                                    pages={data?.pages}
                                    defaultSorted={[{ id: 'id', desc: false }]}
                                    columns={columns}
                                    count={data?.count}
                                    params={params}
                                    extraProps={{
                                        loading: isLoadingSubmissions,
                                    }}
                                />
                                <Divider />
                            </WidgetPaper>
                            {isCreateSubmissionModalOpen &&
                                CreateSubmissionDialog && (
                                    <CreateSubmissionDialog
                                        isOpen={isCreateSubmissionModalOpen}
                                        closeDialog={() =>
                                            setIsCreateSubmissionModalOpen(
                                                false,
                                            )
                                        }
                                        entityId={entityId as string}
                                        entityTypeId={entity?.entity_type.toString()}
                                        initialOrgUnit={entity?.org_unit}
                                    />
                                )}
                        </Grid>
                    </Grid>
                </Box>
            )}
        </>
    );
};

import React, { FunctionComponent, useMemo, useEffect } from 'react';
import Box from '@mui/material/Box/Box';
import {
    AddButton,
    useSafeIntl,
    IntlFormatMessage,
    ConfirmCancelModal,
    makeFullModal,
    LoadingSpinner,
} from 'bluesquare-components';
import { useFormik, FormikProvider } from 'formik';
import { isEqual } from 'lodash';
import {
    useApiTeamsDropdownList,
    useApiTeamsRetrieve,
} from 'Iaso/api/teams/endpoints/teams/teams';
import { TeamDropdown } from 'Iaso/api/teams/models/teamDropdown.zod';
import { EditIconButton } from 'Iaso/components/Buttons/EditIconButton';
import { UserAsyncSelect } from 'Iaso/components/filters/UserAsyncSelect';
import { ColorPicker } from 'Iaso/components/forms/ColorPicker';
import { TeamTypeDropdown } from 'Iaso/domains/teams/components/TeamTypeDropdown';
import { TeamType } from 'Iaso/domains/teams/constants';
import { useGetColors } from 'Iaso/hooks/useGetColors';
import {
    useApiErrorValidation,
    useTranslatedErrors,
} from 'Iaso/libs/validation';
import { commaSeparatedIdsToArray } from 'Iaso/utils/forms';
import { useCurrentUser } from 'Iaso/utils/usersUtils';

import InputComponent from '../../../components/forms/InputComponent';

import { useGetProjectsDropDown } from '../../projects/hooks/requests/useGetProjectsDropDown';
import {
    convertAPIErrorsToState,
    SaveTeamQuery,
    useSaveTeam,
} from '../hooks/requests/useSaveTeam';
import MESSAGES from '../messages';
import { Team } from '../types/team';
import { canHaveSubTeams } from '../utils';
import { useTeamValidation } from '../validation';

type ModalMode = 'create' | 'edit';

type LockableField = 'project' | 'parent';

type Props = {
    id?: number;
    dialogType: ModalMode;
    isOpen: boolean;
    closeDialog: () => void;
    defaultValues?: Pick<Partial<Team>, 'project' | 'parent'>;
    onSuccess?: (team: Team) => void;
    lockedFields?: LockableField[];
};

const formatTitle = (
    dialogType: ModalMode,
    formatMessage: IntlFormatMessage,
) => {
    switch (dialogType) {
        case 'create':
            return formatMessage(MESSAGES.createTeam);
        case 'edit':
            return formatMessage(MESSAGES.editTeam);
        default:
            return formatMessage(MESSAGES.createTeam);
    }
};

const CreateEditTeam: FunctionComponent<Props> = ({
    dialogType,
    id,
    isOpen,
    closeDialog,
    defaultValues,
    onSuccess,
    lockedFields = [],
}) => {
    const { data: colors } = useGetColors();
    const { formatMessage } = useSafeIntl();
    const currentUser = useCurrentUser();
    const { data: team, isFetching: isFetchingTeam } = useApiTeamsRetrieve(
        id as number,
        {
            query: {
                enabled: isOpen && !!id,
            },
        },
    );
    const { data: projectsDropdown, isFetching: isFetchingProjects } =
        useGetProjectsDropDown();
    const projects = team?.project?.id ?? defaultValues?.project;

    const { data: teamsDropdown = [], isFetching: isFetchingTeams } =
        useApiTeamsDropdownList({
            projects: projects ? [projects] : [],
            exclude_ids: id ? [id] : [],
        });

    const { mutateAsync: saveTeam } = useSaveTeam(dialogType);

    const {
        apiErrors,
        payload,
        mutation: save,
    } = useApiErrorValidation<Partial<SaveTeamQuery>, any>({
        mutationFn: saveTeam,
        onSuccess: (savedTeam: Team) => {
            closeDialog();
            formik.resetForm();
            onSuccess?.(savedTeam);
        },
        convertError: convertAPIErrorsToState,
    });

    const schema = useTeamValidation(apiErrors, payload);

    const formik = useFormik({
        initialValues: {
            id,
            name: team?.name,
            description: team?.description,
            project: team?.project?.id ?? defaultValues?.project,
            manager: team?.manager?.id || currentUser.user_id,
            subTeams: team?.sub_teams?.map(({ id }) => id) || [],
            type: team?.type || undefined,
            users: team?.users?.map(({ id }) => id) || [],
            parent: team?.parent ?? defaultValues?.parent,
            color: team?.color,
        },
        enableReinitialize: true,
        validateOnBlur: true,
        validationSchema: schema,
        onSubmit: save,
    });

    const {
        values,
        setFieldValue,
        touched,
        setFieldTouched,
        errors,
        isValid,
        initialValues,
        handleSubmit,
        resetForm,
    } = formik;

    const onChange = (keyValue: string, value: any) => {
        setFieldTouched(keyValue, true);
        if (keyValue === 'users') {
            setFieldValue(keyValue, commaSeparatedIdsToArray(value));
        } else {
            setFieldValue(keyValue, value);
        }
    };

    const getErrors = useTranslatedErrors({
        errors,
        formatMessage,
        touched,
        messages: MESSAGES,
    });

    const titleMessage = formatTitle(dialogType, formatMessage);

    useEffect(() => {
        if (values.type === TeamType.enum.TEAM_OF_USERS) {
            setFieldValue('subTeams', []);
        }
        if (values.type === TeamType.enum.TEAM_OF_TEAMS) {
            setFieldValue('users', []);
        }
    }, [setFieldValue, values.type]);

    const availableChildren: TeamDropdown[] = useMemo(
        () => teamsDropdown.filter(team => values?.parent !== team.value),
        [teamsDropdown, values?.parent],
    );
    const availableParents: TeamDropdown[] | undefined = useMemo(
        () =>
            teamsDropdown.filter(
                team =>
                    canHaveSubTeams(team) &&
                    !values?.subTeams?.includes(team.value),
            ),
        [teamsDropdown, values?.subTeams],
    );

    return (
        <FormikProvider value={formik}>
            <ConfirmCancelModal
                dataTestId="create-team-modal"
                id="create-team-modal"
                open={isOpen}
                closeDialog={closeDialog}
                allowConfirm={isValid && !isEqual(values, initialValues)}
                titleMessage={titleMessage}
                onConfirm={handleSubmit}
                onCancel={() => {
                    resetForm();
                }}
                maxWidth="xs"
                onClose={() => null}
                cancelMessage={MESSAGES.cancel}
                confirmMessage={MESSAGES.save}
            >
                {isFetchingTeam && <LoadingSpinner absolute fixed={false} />}
                <InputComponent
                    keyValue="name"
                    onChange={onChange}
                    value={values.name}
                    errors={getErrors('name')}
                    type="text"
                    label={MESSAGES.name}
                    required
                />
                <Box mt={2}>
                    <UserAsyncSelect
                        keyValue="manager"
                        handleChange={onChange}
                        filterUsers={
                            values.manager ? `${values.manager}` : undefined
                        }
                        label={MESSAGES.manager}
                        multi={false}
                    />
                </Box>
                <InputComponent
                    type="select"
                    keyValue="project"
                    onChange={onChange}
                    value={values.project}
                    errors={getErrors('project')}
                    label={MESSAGES.project}
                    required
                    options={projectsDropdown}
                    loading={isFetchingProjects}
                    disabled={lockedFields.includes('project')}
                />
                <InputComponent
                    keyValue="description"
                    onChange={onChange}
                    value={values.description}
                    errors={getErrors('description')}
                    type="text"
                    label={MESSAGES.description}
                />
                <TeamTypeDropdown
                    keyValue={'type'}
                    onChange={onChange}
                    value={values.type}
                    errors={getErrors('type')}
                />
                <Box mt={2}>
                    {colors && (
                        <ColorPicker
                            currentColor={values.color ?? colors[0]}
                            onChangeColor={color =>
                                setFieldValue('color', color)
                            }
                        />
                    )}
                </Box>
                {values.type === TeamType.enum.TEAM_OF_USERS && (
                    <Box mt={2}>
                        <UserAsyncSelect
                            keyValue="users"
                            handleChange={onChange}
                            filterUsers={
                                values.users
                                    ? values.users.join(',')
                                    : undefined
                            }
                            label={MESSAGES.users}
                            multi
                        />
                    </Box>
                )}
                {values.type === TeamType.enum.TEAM_OF_TEAMS && (
                    <InputComponent
                        type="select"
                        keyValue="subTeams"
                        onChange={(key, value) =>
                            onChange(key, commaSeparatedIdsToArray(value))
                        }
                        value={values.subTeams}
                        errors={getErrors('subTeams')}
                        label={MESSAGES.title}
                        options={availableChildren}
                        loading={isFetchingTeams}
                        multi
                    />
                )}
                <InputComponent
                    type="select"
                    keyValue="parent"
                    onChange={onChange}
                    value={values.parent}
                    errors={getErrors('parent')}
                    label={MESSAGES.parentTeam}
                    options={availableParents}
                    loading={isFetchingTeams}
                    multi={false}
                    disabled={lockedFields.includes('parent')}
                />
            </ConfirmCancelModal>
        </FormikProvider>
    );
};
const AddTeamModal = makeFullModal(CreateEditTeam, AddButton);
const EditTeamModal = makeFullModal(CreateEditTeam, EditIconButton);

export { AddTeamModal, CreateEditTeam, EditTeamModal };

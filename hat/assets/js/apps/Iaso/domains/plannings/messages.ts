import { defineMessages } from 'react-intl';

const MESSAGES = defineMessages({
    title: {
        defaultMessage: 'Planning',
        id: 'iaso.planning.title',
    },
    search: {
        defaultMessage: 'Search',
        id: 'iaso.search',
    },
    publishingStatus: {
        defaultMessage: 'Publishing status',
        id: 'iaso.label.publishingStatus',
    },
    all: {
        defaultMessage: 'Show all',
        id: 'iaso.label.showAll',
    },
    draft: {
        defaultMessage: 'Draft',
        id: 'iaso.label.draft',
    },
    published: {
        defaultMessage: 'Published',
        id: 'iaso.label.published',
    },
    startDatefrom: {
        id: 'iaso.label.startDatefrom',
        defaultMessage: 'Start date from',
    },
    endDateUntil: {
        id: 'iaso.label.endDateUntil',
        defaultMessage: 'End date until',
    },
    period: {
        id: 'iaso.label.period',
        defaultMessage: 'Period',
    },
    actions: {
        defaultMessage: 'Action(s)',
        id: 'iaso.label.actions',
    },
    name: {
        defaultMessage: 'Name',
        id: 'iaso.label.name',
    },
    startDate: {
        id: 'iaso.label.dateFrom',
        defaultMessage: 'Start date',
    },
    endDate: {
        id: 'iaso.label.dateTo',
        defaultMessage: 'End date',
    },
    yes: {
        defaultMessage: 'Yes',
        id: 'iaso.label.yes',
    },
    no: {
        defaultMessage: 'No',
        id: 'iaso.label.no',
    },
    team: {
        defaultMessage: 'Team',
        id: 'iaso.label.team',
    },
    assignments: {
        defaultMessage: 'Assignments',
        id: 'iaso.label.assignments',
    },
    cancel: {
        id: 'iaso.label.cancel',
        defaultMessage: 'Cancel',
    },
    save: {
        id: 'iaso.label.save',
        defaultMessage: 'Save',
    },
    editPlanning: {
        id: 'iaso.label.editPlanning',
        defaultMessage: 'Edit planning',
    },
    createPlanning: {
        id: 'iaso.label.createPlanning',
        defaultMessage: 'Create planning',
    },
    missions: {
        defaultMessage: 'Missions',
        id: 'iaso.missions.title',
    },
    edit: {
        id: 'iaso.label.edit',
        defaultMessage: 'Edit',
    },
    create: {
        id: 'iaso.label.create',
        defaultMessage: 'Create',
    },
    selectOrgUnit: {
        id: 'iaso.plannings.label.selectOrgUnit',
        defaultMessage: 'Target geography',
    },
    duplicatePlanning: {
        id: 'iaso.plannings.label.duplicatePlanning',
        defaultMessage: 'Duplicate planning',
    },
    duplicatedPlanningName: {
        id: 'iaso.plannings.label.duplicatedPlanningName',
        defaultMessage: '{name} (copy)',
    },
    requiredField: {
        id: 'iaso.forms.error.fieldRequired',
        defaultMessage: 'This field is required',
    },
    projectsError: {
        id: 'iaso.snackBar.fetchProjectsError',
        defaultMessage: 'An error occurred while fetching projects list',
    },
    project: {
        id: 'iaso.datasources.label.project',
        defaultMessage: 'Project',
    },
    description: {
        id: 'iaso.versionsDialog.label.description',
        defaultMessage: 'Description',
    },
    invalidDate: {
        id: 'iaso.label.invalidDate',
        defaultMessage: 'Invalid date',
    },
    deletePlanning: {
        id: 'iaso.label.deletePlanning',
        defaultMessage: 'Delete planning : {planningName}',
    },
    deleteWarning: {
        id: 'iaso.label.deleteWarning',
        defaultMessage: 'Are you sure you want to delete {name}?',
    },
    delete: {
        id: 'iaso.label.delete',
        defaultMessage: 'Delete',
    },
    planningAndOrgUnit: {
        id: 'iaso.error.label.planningAndOrgUnit',
        defaultMessage: 'Planning and org unit must be in the same project',
    },
    planningAndForms: {
        id: 'iaso.error.label.planningAndForms',
        defaultMessage: 'Planning and forms must be in the same project',
    },
    planningAndTeams: {
        id: 'iaso.error.label.planningAndTeams',
        defaultMessage: 'Planning and teams must be in the same project',
    },
    planningAndTargetOrgUnitType: {
        id: 'iaso.error.label.planningAndTargetOrgUnitType',
        defaultMessage:
            'Planning and target org unit type must be in the same project',
    },
    noOrgUnitsOfTypeInHierarchy: {
        id: 'iaso.error.label.noOrgUnitsOfTypeInHierarchy',
        defaultMessage:
            'No org units of this type exist below the selected org unit',
    },
    planningsError: {
        id: 'iaso.snackBar.fetchPlanningsError',
        defaultMessage: 'An error occurred while fetching plannings list',
    },
    EndDateBeforeStartDate: {
        id: 'iaso.error.label.EndDateBeforeStartDate',
        defaultMessage: "End date can't before start date",
    },
    startDateAfterEndDate: {
        id: 'iaso.error.label.startDateAfterEndDate',
        defaultMessage: "Start date can't after end date",
    },
    publishedWithoutStartDate: {
        id: 'iaso.error.label.publishedWithoutStartDate',
        defaultMessage: 'Start date must be set when publishing',
    },
    publishedWithoutEndDate: {
        id: 'iaso.error.label.publishedWithoutEndDate',
        defaultMessage: 'End date must be set when publishing',
    },
    projectSelectHelperText: {
        id: 'iaso.label.projectSelectHelperText',
        defaultMessage: 'You must select a project first',
    },
    orgUnit: {
        id: 'iaso.label.orgUnitSingle',
        defaultMessage: 'Org unit',
    },
    pipelines: {
        id: 'iaso.label.pipelines',
        defaultMessage: 'Pipelines',
    },
    targetOrgUnitType: {
        id: 'iaso.label.targetOrgUnitType',
        defaultMessage: 'Assignments level',
    },
    targetOrgUnitTypeInfos: {
        id: 'iaso.label.targetOrgUnitTypeInfos',
        defaultMessage: 'Select the target geography first',
    },
    status: {
        id: 'iaso.label.status',
        defaultMessage: 'Status',
    },
    samplingResults: {
        id: 'iaso.plannings.label.samplingResults',
        defaultMessage: 'Sampling results',
    },
    orgUnitsCount: {
        id: 'iaso.plannings.label.orgUnitsCount',
        defaultMessage: 'Org units count',
    },
    created_at: {
        id: 'iaso.label.created_at',
        defaultMessage: 'Created',
    },
    seeSamplingResults: {
        id: 'iaso.plannings.label.seeSamplingResults',
        defaultMessage: 'See sampling results',
    },
    viewSamplingResultDetails: {
        id: 'iaso.plannings.label.viewSamplingResultDetails',
        defaultMessage: 'View sampling result details',
    },
    samplingName: {
        id: 'iaso.plannings.label.samplingName',
        defaultMessage: 'Sampling name',
    },
    samplingResultCreatedBy: {
        id: 'iaso.forms.created_by',
        defaultMessage: 'Created by',
    },
    samplingResultParameters: {
        id: 'iaso.plannings.label.samplingResultParameters',
        defaultMessage: 'Parameters',
    },
    selectSamplingResult: {
        id: 'iaso.plannings.label.selectSamplingResult',
        defaultMessage: 'Select sampling result',
    },
    openHexaIntegration: {
        defaultMessage: 'Sampling',
        id: 'iaso.assignment.openHexaIntegration',
    },
    pipeline: {
        defaultMessage: 'Pipeline',
        id: 'iaso.assignment.pipeline',
    },
    launch: {
        id: 'iaso.label.launch',
        defaultMessage: 'Launch',
    },
    QUEUED: {
        id: 'iaso.tasks.queued',
        defaultMessage: 'QUEUED',
    },
    RUNNING: {
        id: 'iaso.tasks.running',
        defaultMessage: 'RUNNING',
    },
    ERRORED: {
        id: 'iaso.tasks.errored',
        defaultMessage: 'ERRORED',
    },
    EXPORTED: {
        id: 'iaso.tasks.exported',
        defaultMessage: 'EXPORTED',
    },
    SUCCESS: {
        id: 'iaso.tasks.success',
        defaultMessage: 'SUCCESS',
    },
    SKIPPED: {
        id: 'iaso.tasks.skipped',
        defaultMessage: 'SKIPPED',
    },
    KILLED: {
        id: 'iaso.tasks.killed',
        defaultMessage: 'KILLED',
    },
    addLevel: {
        defaultMessage: 'Add level',
        id: 'iaso.openHexalabel.addLevel',
    },
    removeLevel: {
        defaultMessage: 'Remove level',
        id: 'iaso.openHexalabel.removeLevel',
    },
    collapse: {
        defaultMessage: 'Collapse',
        id: 'iaso.openHexalabel.collapse',
    },
    expand: {
        defaultMessage: 'Expand',
        id: 'iaso.openHexalabel.expand',
    },
    noParameters: {
        defaultMessage: 'No parameters',
        id: 'iaso.label.noParameters',
    },
    close: {
        id: 'iaso.label.close',
        defaultMessage: 'Close',
    },
    criteria: {
        id: 'iaso.plannings.label.criteria',
        defaultMessage: 'Criteria',
    },
    quantity: {
        defaultMessage: 'Qty',
        id: 'iaso.label.quantityShort',
    },
    level: {
        defaultMessage: 'Level',
        id: 'iaso.forms.level',
    },
    excludedOrgUnits: {
        defaultMessage: 'Excluded org units',
        id: 'iaso.openHexalabel.excludedOrgUnits',
    },
    ruralUrban: {
        defaultMessage: 'Rural/Urban',
        id: 'iaso.openHexalabel.ruralUrban',
    },
    urban: {
        defaultMessage: 'Urban',
        id: 'iaso.openHexalabel.urban',
    },
    rural: {
        defaultMessage: 'Rural',
        id: 'iaso.openHexalabel.rural',
    },
    back: {
        defaultMessage: 'Back',
        id: 'iaso.label.back',
    },
    deleteAssignments: {
        id: 'iaso.assignment.deleteAssignmentsForPlanning',
        defaultMessage: 'Delete assignments for planning : {name}',
    },
    deleteAssignmentsWarning: {
        id: 'iaso.assignment.deleteAssignmentsWarning',
        defaultMessage: 'Are you sure you want to delete {count} assignments?',
    },
    deleteAssignmentsInfos: {
        id: 'iaso.assignment.deleteAssignmentsInfos',
        defaultMessage: 'Please delete all assignments first',
    },
    emptyAssignments: {
        id: 'iaso.assignment.emptyAssignments',
        defaultMessage: 'Delete assignments',
    },
    progress: {
        defaultMessage: 'Progress',
        id: 'iaso.tasks.progress',
    },
    bulkDeleteAssignmentsSuccess: {
        id: 'iaso.assignment.bulkDeleteAssignmentsSuccess',
        defaultMessage: 'Assignments deleted successfully',
    },
    deleteAllAssignments: {
        defaultMessage: 'Delete all assignments',
        id: 'iaso.assignment.deleteAllAssignments',
    },
    planningAlreadyPublished: {
        id: 'iaso.planning.label.planningAlreadyPublished',
        defaultMessage: 'Planning is already published',
    },
    confirm: {
        defaultMessage: 'Confirm',
        id: 'iaso.label.confirm',
    },
    planningWarningTitle: {
        defaultMessage: 'Planning edition warning',
        id: 'iaso.planning.label.planningWarningTitle',
    },
    planningWarningMessage: {
        defaultMessage:
            'Planning seems to be active, editing information might impact the actual data collection',
        id: 'iaso.planning.label.planningWarningMessage',
    },
    planning: {
        defaultMessage: 'Planning',
        id: 'iaso.label.planning',
    },
    add: {
        defaultMessage: 'Add',
        id: 'iaso.label.add',
    },
    addMissions: {
        defaultMessage: 'Add missions',
        id: 'iaso.plannings.label.addMissions',
    },
    addMissionsToPlanning: {
        defaultMessage: 'Add missions to this planning',
        id: 'iaso.plannings.label.addMissionsToPlanning',
    },
    searchMission: {
        defaultMessage: 'Search a mission',
        id: 'iaso.plannings.label.searchMission',
    },
    alreadyLinked: {
        defaultMessage: 'Already linked',
        id: 'iaso.plannings.label.alreadyLinked',
    },
    linkMission: {
        defaultMessage: 'Link mission',
        id: 'iaso.plannings.label.linkMission',
    },
    missionSavedIndependently: {
        defaultMessage:
            'Changes are saved directly on the mission, independently of this planning, and apply to every planning using it.',
        id: 'iaso.plannings.label.missionSavedIndependently',
    },
    notSavedYet: {
        defaultMessage: 'Not saved yet',
        id: 'iaso.plannings.label.notSavedYet',
    },
    willBeUnlinked: {
        defaultMessage: 'Will be unlinked',
        id: 'iaso.plannings.label.willBeUnlinked',
    },
    unlinkMission: {
        defaultMessage: 'Unlink mission',
        id: 'iaso.plannings.label.unlinkMission',
    },
    relinkMission: {
        defaultMessage: 'Undo unlink',
        id: 'iaso.plannings.label.relinkMission',
    },
    type: {
        defaultMessage: 'Type',
        id: 'iaso.label.type',
    },
    linkedMissionsCount: {
        defaultMessage: '{count} linked',
        id: 'iaso.plannings.label.linkedMissionsCount',
    },
    noMissionLinked: {
        defaultMessage: 'No mission linked yet',
        id: 'iaso.plannings.label.noMissionLinked',
    },
    noMissionLinkedDescription: {
        defaultMessage:
            'Link an existing mission or create a new one to define what agents collect on the field.',
        id: 'iaso.plannings.label.noMissionLinkedDescription',
    },
    planningDetails: {
        defaultMessage: 'Planning details',
        id: 'iaso.plannings.label.planningDetails',
    },
    viewDetails: {
        defaultMessage: 'View details',
        id: 'iaso.label.viewDetails',
    },
    deprecated: {
        defaultMessage: 'Deprecated',
        id: 'iaso.plannings.label.deprecated',
    },
    readOnlyPlanning: {
        defaultMessage: 'This planning is read only.',
        id: 'iaso.plannings.label.readOnlyPlanning',
    },
    deprecatedPlanningInfos: {
        defaultMessage:
            'It was created before missions were introduced and can no longer be edited.',
        id: 'iaso.plannings.label.deprecatedPlanningInfos',
    },
    openAssignments: {
        defaultMessage: 'Open assignments',
        id: 'iaso.plannings.label.openAssignments',
    },
    assignmentsForPlanning: {
        defaultMessage: 'Assignments for planning: {name}',
        id: 'iaso.plannings.label.assignmentsForPlanning',
    },
    info: {
        defaultMessage: 'Info',
        id: 'iaso.plannings.label.info',
    },
    levelsAndTeams: {
        defaultMessage: 'Levels & teams',
        id: 'iaso.plannings.label.levelsAndTeams',
    },
    targetGeographyAndRootTeam: {
        defaultMessage: 'Target geography and root team',
        id: 'iaso.plannings.label.targetGeographyAndRootTeam',
    },
    targetGeographyAndRootTeamInfos: {
        defaultMessage:
            'Select the org unit this planning covers, then the team responsible for it. The team hierarchy defines the levels below.',
        id: 'iaso.plannings.label.targetGeographyAndRootTeamInfos',
    },
    rootTeam: {
        defaultMessage: 'Root team',
        id: 'iaso.plannings.label.rootTeam',
    },
    createNewRootTeam: {
        defaultMessage: 'Create new root team',
        id: 'iaso.plannings.label.createNewRootTeam',
    },
    or: {
        defaultMessage: 'or',
        id: 'iaso.plannings.label.or',
    },
    teamHierarchy: {
        defaultMessage: 'Team hierarchy',
        id: 'iaso.plannings.label.teamHierarchy',
    },
    teamHierarchyInfos: {
        defaultMessage:
            'Build the hierarchy below the root team. Changes update the levels automatically.',
        id: 'iaso.plannings.label.teamHierarchyInfos',
    },
    selectProjectFirst: {
        defaultMessage:
            'Select a project in the Info tab to choose a target geography and a root team.',
        id: 'iaso.plannings.label.selectProjectFirst',
    },
    selectRootTeamFirst: {
        defaultMessage: 'Select a root team to build its hierarchy.',
        id: 'iaso.plannings.label.selectRootTeamFirst',
    },
    orgUnitsToAssign: {
        defaultMessage: 'Org units to assign',
        id: 'iaso.plannings.label.orgUnitsToAssign',
    },
    orgUnitLevelsInfos: {
        defaultMessage:
            '{count, plural, one {# level} other {# levels}} computed from the team hierarchy.',
        id: 'iaso.plannings.label.orgUnitLevelsInfos',
    },
    orgUnitLevelsTypesInfos: {
        defaultMessage:
            'Each level goes one step down the org unit tree: level 1 offers the org unit types directly below the root org unit, ' +
            'and each next level offers the types directly below the ones of the level above.',
        id: 'iaso.plannings.label.orgUnitLevelsTypesInfos',
    },
    orgUnitLevelsGroupsInfos: {
        defaultMessage:
            'Groups only list those containing org units of the selected types, to narrow the level down.',
        id: 'iaso.plannings.label.orgUnitLevelsGroupsInfos',
    },
    levelNumber: {
        defaultMessage: 'Level {number}',
        id: 'iaso.plannings.label.levelNumber',
    },
    rootLevel: {
        defaultMessage: 'Root level',
        id: 'iaso.plannings.label.rootLevel',
    },
    deepestLevel: {
        defaultMessage: 'Deepest level',
        id: 'iaso.plannings.label.deepestLevel',
    },
    teamsAndUsers: {
        defaultMessage: 'Teams and users',
        id: 'iaso.plannings.label.teamsAndUsers',
    },
    orgUnitTypes: {
        defaultMessage: 'Org unit types',
        id: 'iaso.plannings.label.orgUnitTypes',
    },
    orgUnitGroups: {
        defaultMessage: 'Org unit groups',
        id: 'iaso.plannings.label.orgUnitGroups',
    },
    orgUnits: {
        defaultMessage: 'Org units',
        id: 'iaso.plannings.label.orgUnits',
    },
    allOrgUnits: {
        defaultMessage: 'All org units',
        id: 'iaso.plannings.label.allOrgUnits',
    },
    selectGeographyAndRootTeamFirst: {
        defaultMessage:
            'Select a target geography and a root team to define the levels.',
        id: 'iaso.plannings.label.selectGeographyAndRootTeamFirst',
    },
    mixedOrgUnitTypeDepths: {
        defaultMessage: 'Org unit types of a level must be at the same depth',
        id: 'iaso.plannings.label.mixedOrgUnitTypeDepths',
    },
    notDirectlyBelowLevelAbove: {
        defaultMessage: 'Org unit types must be directly below the level above',
        id: 'iaso.plannings.label.notDirectlyBelowLevelAbove',
    },
    selectLevelAboveTypesFirst: {
        defaultMessage: 'Select the org unit types of the level above first',
        id: 'iaso.plannings.label.selectLevelAboveTypesFirst',
    },
    groupsWithoutLevelOrgUnits: {
        defaultMessage: "No org units of this level's types in: {groups}",
        id: 'iaso.plannings.label.groupsWithoutLevelOrgUnits',
    },
    explore: {
        defaultMessage: 'Explore',
        id: 'iaso.plannings.label.explore',
    },
    exploreModeTooltip: {
        defaultMessage: 'Browse teams and open subteams',
        id: 'iaso.plannings.label.exploreModeTooltip',
    },
    assign: {
        defaultMessage: 'Assign',
        id: 'iaso.plannings.label.assign',
    },
    assignModeTooltip: {
        defaultMessage: 'Assign org units to team members',
        id: 'iaso.plannings.label.assignModeTooltip',
    },
    assignmentsMode: {
        defaultMessage: 'Mode',
        id: 'iaso.plannings.label.assignmentsMode',
    },
    editingPublishedPlanning: {
        defaultMessage: 'You are editing a published planning.',
        id: 'iaso.plannings.label.editingPublishedPlanning',
    },
    editingPublishedPlanningDetails: {
        defaultMessage:
            'Every assignment change is sent to the agents concerned at their next synchronisation and can change the work they are doing on the field.',
        id: 'iaso.plannings.label.editingPublishedPlanningDetails',
    },
    teamsPanelExploreHelp: {
        defaultMessage:
            'Click a member to open it and see how its area is split. Switch to Assign to change assignments.',
        id: 'iaso.plannings.label.teamsPanelExploreHelp',
    },
    teamsPanelAssignHelp: {
        defaultMessage:
            'Pick who receives org units, then click them on the map or in the list. Picking a member of a sub-team shows the area of that sub-team.',
        id: 'iaso.plannings.label.teamsPanelAssignHelp',
    },
    teamsPanelAssignNote: {
        defaultMessage:
            'Clicking an org unit already assigned to the selected member unassigns it. Reassigning an org unit clears the assignments made below it.',
        id: 'iaso.plannings.label.teamsPanelAssignNote',
    },
    hideTeams: {
        defaultMessage: 'Hide teams',
        id: 'iaso.plannings.label.hideTeams',
    },
    openTeam: {
        defaultMessage: 'Open {name}',
        id: 'iaso.plannings.label.openTeam',
    },
    targetGeographyCaption: {
        defaultMessage: '{name} (target geography)',
        id: 'iaso.plannings.label.targetGeographyCaption',
    },
    map: {
        defaultMessage: 'Map',
        id: 'iaso.label.map',
    },
    list: {
        defaultMessage: 'List',
        id: 'iaso.label.list',
    },
    parent: {
        defaultMessage: 'Parent',
        id: 'iaso.label.parent',
    },
    assignment: {
        defaultMessage: 'Assignment',
        id: 'iaso.plannings.label.assignment',
    },
    below: {
        defaultMessage: 'Below',
        id: 'iaso.plannings.label.below',
    },
    belowAssigned: {
        defaultMessage: '{assigned} of {total} assigned',
        id: 'iaso.plannings.label.belowAssigned',
    },
    assignmentProgressHelp: {
        defaultMessage:
            'Org units in the area of {team} that are assigned to its members',
        id: 'iaso.plannings.label.assignmentProgressHelp',
    },
    notOnMap: {
        defaultMessage: 'No shape or point: not shown on the map',
        id: 'iaso.plannings.label.notOnMap',
    },
    noOrgUnitsToAssign: {
        defaultMessage: 'No org units to assign on this level',
        id: 'iaso.plannings.label.noOrgUnitsToAssign',
    },
    allOrgUnitsAssigned: {
        defaultMessage: 'All org units are assigned.',
        id: 'iaso.plannings.label.allOrgUnitsAssigned',
    },
    showOnlyUnassignedOrgUnits: {
        defaultMessage: 'Show only unassigned org units',
        id: 'iaso.plannings.label.showOnlyUnassignedOrgUnits',
    },
    showAllOrgUnits: {
        defaultMessage: 'Show all org units',
        id: 'iaso.plannings.label.showAllOrgUnits',
    },
    showOnlyAssignableOrgUnits: {
        defaultMessage: 'Show only org units that can be assigned',
        id: 'iaso.plannings.label.showOnlyAssignableOrgUnits',
    },
    findOrgUnit: {
        defaultMessage: 'Find an org unit',
        id: 'iaso.plannings.label.findOrgUnit',
    },
    findOrgUnitCaption: {
        defaultMessage:
            'Only the org unit levels used by this planning are listed. Showing an org unit opens the team that assigns it.',
        id: 'iaso.plannings.label.findOrgUnitCaption',
    },
    findOrgUnitTooManyRows: {
        defaultMessage:
            'Only the first {count} org units are listed. Refine your search to see the others.',
        id: 'iaso.plannings.label.findOrgUnitTooManyRows',
    },
    loadingAllOrgUnits: {
        defaultMessage:
            'Loading all org units: the results are not complete yet.',
        id: 'iaso.plannings.label.loadingAllOrgUnits',
    },
    noOrgUnitMatchesSearch: {
        defaultMessage: 'No org unit matches your search.',
        id: 'iaso.plannings.label.noOrgUnitMatchesSearch',
    },
    searchByName: {
        defaultMessage: 'Search by name',
        id: 'iaso.plannings.label.searchByName',
    },
    show: {
        defaultMessage: 'Show',
        id: 'iaso.plannings.label.show',
    },
    clearFoundOrgUnit: {
        defaultMessage: 'Clear the found org unit',
        id: 'iaso.plannings.label.clearFoundOrgUnit',
    },
    findOrgUnitError: {
        defaultMessage: 'Could not locate this org unit in the planning teams.',
        id: 'iaso.plannings.label.findOrgUnitError',
    },
    mapExploreHintTeams: {
        defaultMessage:
            'Explore: each org unit is colored by the sub-team it is assigned to. Click it to open the sub-team and see how its area is split. Switch to Assign to change assignments.',
        id: 'iaso.plannings.label.mapExploreHintTeams',
    },
    mapExploreHintUsers: {
        defaultMessage:
            'Explore: each org unit is colored by the user it is assigned to. Switch to Assign to change assignments.',
        id: 'iaso.plannings.label.mapExploreHintUsers',
    },
    mapAssignHint: {
        defaultMessage:
            'Assign: click an org unit to assign it to {member}, click it again to unassign it. Only the org units inside the area of {team} can be assigned, the others are dimmed.',
        id: 'iaso.plannings.label.mapAssignHint',
    },
    assignParentTeamFirst: {
        defaultMessage: 'Assign org units to {team} first',
        id: 'iaso.plannings.label.assignParentTeamFirst',
    },
    assignTeamHasNoArea: {
        defaultMessage:
            '{team} has no org unit to split yet. Open {parentTeam} and assign org units to {team} first.',
        id: 'iaso.plannings.label.assignTeamHasNoArea',
    },
    clearAssignmentsBelowTitle: {
        defaultMessage: 'Remove the assignments made inside {name}?',
        id: 'iaso.plannings.label.clearAssignmentsBelowTitle',
    },
    clearAssignmentsBelowOnReassign: {
        defaultMessage:
            'Org units inside {name} were already assigned by its current assignee. Reassigning {name} removes those assignments.',
        id: 'iaso.plannings.label.clearAssignmentsBelowOnReassign',
    },
    clearAssignmentsBelowOnUnassign: {
        defaultMessage:
            'Org units inside {name} were already assigned by its current assignee. Unassigning {name} removes those assignments.',
        id: 'iaso.plannings.label.clearAssignmentsBelowOnUnassign',
    },
    publishedPlanningConfirmationTitle: {
        defaultMessage: 'Assign org units in a published planning?',
        id: 'iaso.plannings.label.publishedPlanningConfirmationTitle',
    },
    publishedPlanningConfirmationText: {
        defaultMessage:
            'This planning is published. New assignments are sent to the agents concerned at their next synchronisation and may change the work they planned on the field.',
        id: 'iaso.plannings.label.publishedPlanningConfirmationText',
    },
    publishedPlanningConfirmationNote: {
        defaultMessage:
            'You will not be asked again until you leave this page.',
        id: 'iaso.plannings.label.publishedPlanningConfirmationNote',
    },
    orgUnitsAssigned: {
        defaultMessage: 'Org units assigned',
        id: 'iaso.plannings.label.orgUnitsAssigned',
    },
    removeMemberAssignments: {
        defaultMessage: 'Remove the assignments of this member',
        id: 'iaso.plannings.label.removeMemberAssignments',
    },
    removeAssignments: {
        defaultMessage: 'Remove assignments',
        id: 'iaso.plannings.label.removeAssignments',
    },
    removeMemberAssignmentsText: {
        defaultMessage: 'Remove the {count} assignments of {member}?',
        id: 'iaso.plannings.label.removeMemberAssignmentsText',
    },
    removeTeamAssignmentsBelowText: {
        defaultMessage:
            'Assignments made by {member} inside them are removed too.',
        id: 'iaso.plannings.label.removeTeamAssignmentsBelowText',
    },
    deleteAreaAssignments: {
        defaultMessage: 'Delete assignments of {team}',
        id: 'iaso.plannings.label.deleteAreaAssignments',
    },
    deleteAreaAssignmentsText: {
        defaultMessage:
            'Delete the {count} assignments made inside the area of {team}, and the ones made inside them? The area itself stays assigned to {team}.',
        id: 'iaso.plannings.label.deleteAreaAssignmentsText',
    },
    deleteAllAssignmentsText: {
        defaultMessage:
            'Delete all {count} assignments of this planning? This cannot be undone.',
        id: 'iaso.plannings.label.deleteAllAssignmentsText',
    },
    bulkAssignTooltip: {
        defaultMessage: 'Assign several org units to {member}',
        id: 'iaso.plannings.label.bulkAssignTooltip',
    },
    bulkAssignTitle: {
        defaultMessage: 'Assign org units of {team}',
        id: 'iaso.plannings.label.bulkAssignTitle',
    },
    bulkAssignTo: {
        defaultMessage: 'Assign to {member}',
        id: 'iaso.plannings.label.bulkAssignTo',
    },
    filterByName: {
        defaultMessage: 'Filter by name',
        id: 'iaso.plannings.label.filterByName',
    },
    selectAll: {
        defaultMessage: 'Select all',
        id: 'iaso.label.selectAll',
    },
    selectUnassigned: {
        defaultMessage: 'Select unassigned',
        id: 'iaso.plannings.label.selectUnassigned',
    },
    unselectAll: {
        defaultMessage: 'Unselect all',
        id: 'iaso.label.unSelectAll',
    },
    selectedOrgUnitsCount: {
        defaultMessage: '{count} org units selected',
        id: 'iaso.plannings.label.selectedOrgUnitsCount',
    },
    noOrgUnitSelected: {
        defaultMessage: 'No org unit selected',
        id: 'iaso.plannings.label.noOrgUnitSelected',
    },
    unassignSelected: {
        defaultMessage: 'Unassign selected',
        id: 'iaso.plannings.label.unassignSelected',
    },
    clearSelectionAssignmentsBelowTitle: {
        defaultMessage: 'Remove the assignments made inside?',
        id: 'iaso.plannings.label.clearSelectionAssignmentsBelowTitle',
    },
    clearSelectionAssignmentsBelowText: {
        defaultMessage:
            '{count} of the selected org units contain assignments made by their current assignee. Those assignments are removed.',
        id: 'iaso.plannings.label.clearSelectionAssignmentsBelowText',
    },
    noOrgUnitMatchesFilter: {
        defaultMessage: 'No org unit matches the filter',
        id: 'iaso.plannings.label.noOrgUnitMatchesFilter',
    },
    bulkAssignSelected: {
        defaultMessage:
            '{count} selected. Org units already assigned to another member are reassigned.',
        id: 'iaso.plannings.label.bulkAssignSelected',
    },
    bulkAssignUnassigns: {
        defaultMessage:
            '{count} unchecked org units of {member} are unassigned.',
        id: 'iaso.plannings.label.bulkAssignUnassigns',
    },
    bulkAssignClearsBelow: {
        defaultMessage:
            '{count} of them have assignments made inside them, which are removed.',
        id: 'iaso.plannings.label.bulkAssignClearsBelow',
    },
    mapHintNoMember: {
        defaultMessage:
            'This team has no member. Add members in the team hierarchy of the planning.',
        id: 'iaso.plannings.label.mapHintNoMember',
    },
    mapHintPickMember: {
        defaultMessage:
            'Pick a member in the teams panel to assign org units to it.',
        id: 'iaso.plannings.label.mapHintPickMember',
    },
    showHelp: {
        defaultMessage: 'Show help',
        id: 'iaso.plannings.label.showHelp',
    },
    hideHelp: {
        defaultMessage: 'Hide help',
        id: 'iaso.plannings.label.hideHelp',
    },
    legend: {
        defaultMessage: 'Legend',
        id: 'iaso.plannings.label.legend',
    },
    assignedTo: {
        defaultMessage: 'Assigned to',
        id: 'iaso.plannings.label.assignedTo',
    },
    unassigned: {
        defaultMessage: 'Unassigned',
        id: 'iaso.plannings.label.unassigned',
    },
    areaOf: {
        defaultMessage: 'Area of {name}',
        id: 'iaso.plannings.label.areaOf',
    },
    orgUnitsOffMap: {
        defaultMessage:
            '{count, plural, ' +
            'one {# org unit has no shape or point. It is not on the map but appears in the list.} ' +
            'other {# org units have no shape or point. They are not on the map but appear in the list.}}',
        id: 'iaso.plannings.label.orgUnitsOffMap',
    },
    newPlanning: {
        defaultMessage: 'New planning',
        id: 'iaso.plannings.label.newPlanning',
    },
    fieldsToFix: {
        defaultMessage: 'Fields to fix: {fields}',
        id: 'iaso.plannings.label.fieldsToFix',
    },
    cantSaveFieldsToFix: {
        defaultMessage:
            "Can't save, required fields are missing or invalid in:",
        id: 'iaso.plannings.label.cantSaveFieldsToFix',
    },
    noOrgUnitOfType: {
        defaultMessage:
            'No org unit of type {type} under {orgUnit}. Remove it or pick a deeper type.',
        id: 'iaso.plannings.label.noOrgUnitOfType',
    },
    noOrgUnitInGroups: {
        defaultMessage:
            'The selected groups contain none of these org units. Nothing will be assigned at this level.',
        id: 'iaso.plannings.label.noOrgUnitInGroups',
    },
    emptyLevelAbove: {
        defaultMessage:
            'The level above has no org unit, so these org units have no parent to be assigned from.',
        id: 'iaso.plannings.label.emptyLevelAbove',
    },
    howCountIsComputed: {
        defaultMessage: 'How {count} org units are computed',
        id: 'iaso.plannings.label.howCountIsComputed',
    },
    typeUnderOrgUnit: {
        defaultMessage: '{type} under {orgUnit}',
        id: 'iaso.plannings.label.typeUnderOrgUnit',
    },
    notInSelectedGroups: {
        defaultMessage: 'Not in the selected groups',
        id: 'iaso.plannings.label.notInSelectedGroups',
    },
    assignableAtLevel: {
        defaultMessage: 'Assignable at level {number}',
        id: 'iaso.plannings.label.assignableAtLevel',
    },
    samplingPipelines: {
        id: 'iaso.plannings.label.samplingPipelines',
        defaultMessage: 'Sampling pipelines',
    },
    samplingLevelsFollowPlanning: {
        id: 'iaso.plannings.label.samplingLevelsFollowPlanning',
        defaultMessage:
            'Levels follow the levels of the planning. Set a quantity for each level.',
    },
    samplingLevelWithoutType: {
        id: 'iaso.plannings.label.samplingLevelWithoutType',
        defaultMessage:
            'This level has no org unit type yet. Set it in "Org units to assign" first.',
    },
    sampledOrgUnitType: {
        id: 'iaso.plannings.label.sampledOrgUnitType',
        defaultMessage: 'Sampled org unit type',
    },
    newSampling: {
        id: 'iaso.plannings.label.newSampling',
        defaultMessage: 'New sampling',
    },
    samplings: {
        id: 'iaso.plannings.label.samplings',
        defaultMessage: 'Samplings',
    },
    samplingsDialogInfos: {
        id: 'iaso.plannings.label.samplingsDialogInfos',
        defaultMessage:
            'Sampling pipelines run in OpenHEXA and create an org unit group. Using a sampling adds its group to the org unit groups of every level.',
    },
    samplingLevels: {
        id: 'iaso.plannings.label.samplingLevels',
        defaultMessage: 'Levels',
    },
    samplingSucceeded: {
        id: 'iaso.plannings.label.samplingSucceeded',
        defaultMessage: 'Succeeded',
    },
    samplingRunning: {
        id: 'iaso.plannings.label.samplingRunning',
        defaultMessage: 'Running',
    },
    samplingFailed: {
        id: 'iaso.plannings.label.samplingFailed',
        defaultMessage: 'Failed',
    },
    noSamplings: {
        id: 'iaso.plannings.label.noSamplings',
        defaultMessage: 'No sampling yet for this planning.',
    },
    onlySucceededSamplingsCanBeUsed: {
        id: 'iaso.plannings.label.onlySucceededSamplingsCanBeUsed',
        defaultMessage: 'Running and failed samplings cannot be used.',
    },
    useThisSampling: {
        id: 'iaso.plannings.label.useThisSampling',
        defaultMessage: 'Use this sampling',
    },
    samplingUnknownLevels: {
        id: 'iaso.plannings.label.samplingUnknownLevels',
        defaultMessage:
            'The sampled levels of sampling {id} are unknown, so they cannot be matched with the planning levels.',
    },
    samplingLevelsCountMismatch: {
        id: 'iaso.plannings.label.samplingLevelsCountMismatch',
        defaultMessage:
            'Sampling {id} has {sampledCount, plural, one {# sampled level} other {# sampled levels}} ' +
            'but the planning has {planningCount, plural, one {# level} other {# levels}} below the root. ' +
            'Launch a new sampling or adjust the team hierarchy.',
    },
    samplingLevelDepthMismatch: {
        id: 'iaso.plannings.label.samplingLevelDepthMismatch',
        defaultMessage:
            'In sampling {id}, {typeName} is not at the depth of level {levelNumber}. Launch a new sampling or adjust the team hierarchy.',
    },
    samplingInUse: {
        id: 'iaso.plannings.label.samplingInUse',
        defaultMessage:
            'Org unit groups filled from sampling {id} ({pipeline}). You can still edit them.',
    },
    stopUsingSampling: {
        id: 'iaso.plannings.label.stopUsingSampling',
        defaultMessage: 'Stop using this sampling',
    },
});

export default MESSAGES;

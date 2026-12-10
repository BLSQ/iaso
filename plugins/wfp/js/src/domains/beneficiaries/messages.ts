import { defineMessages } from 'react-intl';

const MESSAGES = defineMessages({
    entities: {
        id: 'iaso.wfp.beneficiaries.etl',
        defaultMessage: 'ETL beneficiaries',
    },
    entityType: {
        id: 'iaso.entityTypes.label',
        defaultMessage: 'Entity type',
    },
    programme: {
        id: 'iaso.wfp.beneficiaries.programme',
        defaultMessage: 'Programme',
    },
    programmeTooltip: {
        id: 'iaso.wfp.beneficiaries.programmeTooltip',
        defaultMessage:
            'The programme of the journeys: it gives the referrals to choose from',
    },
    cooperationPartner: {
        id: 'iaso.wfp.beneficiaries.cooperationPartner',
        defaultMessage: 'Cooperation partner',
    },
    cooperationPartnerTooltip: {
        id: 'iaso.wfp.beneficiaries.cooperationPartnerTooltip',
        defaultMessage:
            'Only the visits made in the facilities of this cooperation partner',
    },
    integratedNutritionFacility: {
        id: 'iaso.wfp.beneficiaries.integratedNutritionFacility',
        defaultMessage: 'Integrated nutrition facility',
    },
    integratedNutritionFacilityTooltip: {
        id: 'iaso.wfp.beneficiaries.integratedNutritionFacilityTooltip',
        defaultMessage:
            'One facility of the selected cooperation partner — pick a partner first',
    },
    homeVisit: {
        id: 'iaso.wfp.beneficiaries.homeVisit',
        defaultMessage: 'Home visit',
    },
    homeVisitTooltip: {
        id: 'iaso.wfp.beneficiaries.homeVisitTooltip',
        defaultMessage:
            'Beneficiaries to follow up at home, as found in the visit period',
    },
    referralTooltip: {
        id: 'iaso.wfp.beneficiaries.referralTooltip',
        defaultMessage:
            'The referrals from the selected programme — pick a programme first',
    },
    referral: {
        id: 'iaso.wfp.beneficiaries.referral',
        defaultMessage: 'Referral',
    },
    beneficiaryExport: {
        id: 'iaso.wfp.beneficiaries.beneficiaryExport',
        defaultMessage: 'Beneficiary Export',
    },
    beneficiaryManagement: {
        id: 'iaso.wfp.beneficiaries.beneficiaryManagement',
        defaultMessage: 'Beneficiary management',
    },
    category: {
        id: 'iaso.wfp.beneficiaries.category',
        defaultMessage: 'Category',
    },
    search: {
        id: 'iaso.wfp.beneficiaries.search',
        defaultMessage: 'Entity id, UUID or progress id',
    },
    entityId: {
        id: 'iaso.wfp.beneficiaries.entityId',
        defaultMessage: 'Entity id',
    },
    progressId: {
        id: 'iaso.wfp.beneficiaries.progressId',
        defaultMessage: 'Progress id',
    },
    visitDateFrom: {
        id: 'iaso.wfp.beneficiaries.visitDateFrom',
        defaultMessage: 'Visited from',
    },
    visitDateTo: {
        id: 'iaso.wfp.beneficiaries.visitDateTo',
        defaultMessage: 'Visited until',
    },
    periodRequired: {
        id: 'iaso.wfp.beneficiaries.periodRequired',
        defaultMessage:
            'Select the visit period (visited from and visited until) and search to download',
    },
    visitDateTooltip: {
        id: 'iaso.wfp.beneficiaries.visitDateTooltip',
        defaultMessage:
            'Only the beneficiaries visited in this period for an ongoing journey (not exited yet)',
    },
    uuid: {
        id: 'iaso.label.uuid',
        defaultMessage: 'UUID',
    },
    gender: {
        id: 'iaso.entities.gender',
        defaultMessage: 'Gender',
    },
    birthDate: {
        id: 'iaso.wfp.beneficiaries.birthDate',
        defaultMessage: 'Birth date',
    },
    journeys: {
        id: 'iaso.wfp.beneficiaries.journeys',
        defaultMessage: 'Journeys',
    },
    visits: {
        id: 'iaso.wfp.beneficiaries.visits',
        defaultMessage: 'Visits',
    },
    lastVisit: {
        id: 'iaso.entities.lastVisit',
        defaultMessage: 'Last visit',
    },
    seeEntity: {
        id: 'iaso.wfp.beneficiaries.seeEntity',
        defaultMessage: 'Entity in IASO',
    },
    journey: {
        id: 'iaso.wfp.beneficiaries.journey',
        defaultMessage: 'Journey {number}',
    },
    noProgramme: {
        id: 'iaso.wfp.beneficiaries.noProgramme',
        defaultMessage: 'No programme',
    },
    ongoing: {
        id: 'iaso.wfp.beneficiaries.ongoing',
        defaultMessage: 'ongoing',
    },
    exit: {
        id: 'iaso.wfp.beneficiaries.exit',
        defaultMessage: 'exit: {exitType}',
    },
    admission: {
        id: 'iaso.wfp.beneficiaries.admission',
        defaultMessage: 'admission: {admissionType}',
    },
    admissionCriteria: {
        id: 'iaso.wfp.beneficiaries.admissionCriteria',
        defaultMessage: 'admission criteria: {admissionCriteria}',
    },
    noVisits: {
        id: 'iaso.wfp.beneficiaries.noVisits',
        defaultMessage: 'No visits',
    },
    date: {
        id: 'iaso.label.date',
        defaultMessage: 'Date',
    },
    visitStatus: {
        id: 'iaso.wfp.beneficiaries.visitStatus',
        defaultMessage: 'Status',
    },
    referralToSc: {
        id: 'iaso.wfp.beneficiaries.referralToSc',
        defaultMessage: 'Referral To SC',
    },
    referralToPhc: {
        id: 'iaso.wfp.beneficiaries.referralToPhc',
        defaultMessage: 'Referral To PHC',
    },
    noWeightGain: {
        id: 'iaso.wfp.beneficiaries.noWeightGain',
        defaultMessage: 'No Weight Gain',
    },
    nextVisitDate: {
        id: 'iaso.wfp.beneficiaries.nextVisitDate',
        defaultMessage: 'Next visit date',
    },
    orgUnit: {
        id: 'iaso.label.orgUnitSingle',
        defaultMessage: 'Org unit',
    },
    muac: {
        id: 'iaso.wfp.beneficiaries.muac',
        defaultMessage: 'MUAC',
    },
    whz: {
        id: 'iaso.wfp.beneficiaries.whz',
        defaultMessage: 'WHZ',
    },
    oedema: {
        id: 'iaso.wfp.beneficiaries.oedema',
        defaultMessage: 'Oedema',
    },
    entryPoint: {
        id: 'iaso.wfp.beneficiaries.entryPoint',
        defaultMessage: 'Entry point',
    },
    assistance: {
        id: 'iaso.wfp.beneficiaries.assistance',
        defaultMessage: 'Assistance',
    },
    submission: {
        id: 'iaso.instance.titleSingle',
        defaultMessage: 'Submission',
    },
    yes: {
        id: 'iaso.label.yes',
        defaultMessage: 'Yes',
    },
    no: {
        id: 'iaso.label.no',
        defaultMessage: 'No',
    },
    rawData: {
        id: 'iaso.wfp.beneficiaries.rawData',
        defaultMessage: 'raw data',
    },
    register: {
        id: 'iaso.wfp.beneficiaries.register',
        defaultMessage: 'beneficiary register',
    },
    eligibleBeneficiaries: {
        id: 'iaso.wfp.beneficiaries.eligibleBeneficiaries',
        defaultMessage: 'eligible beneficiaries',
    },
    beneficiaryData: {
        id: 'iaso.wfp.beneficiaries.beneficiaryData',
        defaultMessage: 'Beneficiary data',
    },
    debug: {
        id: 'iaso.wfp.beneficiaries.debug',
        defaultMessage: 'Debug',
    },
    close: {
        id: 'iaso.label.close',
        defaultMessage: 'Close',
    },
    loading: {
        id: 'iaso.label.loading',
        defaultMessage: 'Loading',
    },
    couldNotLoadData: {
        id: 'iaso.wfp.beneficiaries.couldNotLoadData',
        defaultMessage: 'Could not load the data',
    },
    couldNotLoadSubmission: {
        id: 'iaso.wfp.beneficiaries.couldNotLoadSubmission',
        defaultMessage: 'Could not load the submission',
    },
    none: {
        id: 'iaso.wfp.beneficiaries.none',
        defaultMessage: 'none',
    },
    noJourneys: {
        id: 'iaso.wfp.beneficiaries.noJourneys',
        defaultMessage: 'No journeys',
    },
    actions: {
        id: 'iaso.label.actions',
        defaultMessage: 'Action(s)',
    },
    noBeneficiaries: {
        id: 'iaso.wfp.beneficiaries.noBeneficiaries',
        defaultMessage: 'No beneficiaries found',
    },
    entityTitle: {
        id: 'iaso.wfp.beneficiaries.entityTitle',
        defaultMessage: 'Entity {id} · {entityType}',
    },
    created: {
        id: 'iaso.wfp.beneficiaries.created',
        defaultMessage: 'Created',
    },
    deleted: {
        id: 'iaso.wfp.beneficiaries.deleted',
        defaultMessage: 'Deleted',
    },
    etlGender: {
        id: 'iaso.wfp.beneficiaries.etlGender',
        defaultMessage: 'ETL gender',
    },
    etlBirthDate: {
        id: 'iaso.wfp.beneficiaries.etlBirthDate',
        defaultMessage: 'ETL birth date',
    },
    etlGuidelines: {
        id: 'iaso.wfp.beneficiaries.etlGuidelines',
        defaultMessage: 'ETL guidelines',
    },
    referenceForm: {
        id: 'iaso.entityTypes.referenceForm',
        defaultMessage: 'Reference form',
    },
    referenceFormSubmission: {
        id: 'iaso.wfp.beneficiaries.referenceFormSubmission',
        defaultMessage: 'Reference form · submission {id}',
    },
    noReferenceData: {
        id: 'iaso.wfp.beneficiaries.noReferenceData',
        defaultMessage: 'No reference form data',
    },
    linkedSubmissions: {
        id: 'iaso.wfp.beneficiaries.linkedSubmissions',
        defaultMessage: 'Submissions linked to the entity ({count})',
    },
    noSubmissions: {
        id: 'iaso.wfp.beneficiaries.noSubmissions',
        defaultMessage: 'No submissions',
    },
    noFields: {
        id: 'iaso.wfp.beneficiaries.noFields',
        defaultMessage: 'No fields',
    },
    deletedTag: {
        id: 'iaso.wfp.beneficiaries.deletedTag',
        defaultMessage: '(deleted)',
    },
    deviceDate: {
        id: 'iaso.wfp.beneficiaries.deviceDate',
        defaultMessage: 'device: {date}',
    },
    syncedDate: {
        id: 'iaso.wfp.beneficiaries.syncedDate',
        defaultMessage: 'synced: {date}',
    },
    updatedDate: {
        id: 'iaso.wfp.beneficiaries.updatedDate',
        defaultMessage: 'updated: {date}',
    },
    openSubmission: {
        id: 'iaso.wfp.beneficiaries.openSubmission',
        defaultMessage: 'Open submission',
    },
});

export default MESSAGES;

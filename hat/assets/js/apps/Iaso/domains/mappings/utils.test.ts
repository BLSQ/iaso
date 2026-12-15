import { describe, expect, it } from 'vitest';
import {
    buildQuestionMapping,
    matchesDhis2Search,
    ORG_UNIT_IASO_FIELD,
    VALUE_FROM_FORM,
} from './utils';

const aggregateElement = { id: 'deBelgium', valueType: 'NUMBER' };
const facility = {
    dataElement: { id: 'deFacility', valueType: 'ORGANISATION_UNIT' },
};
const weight = { dataElement: { id: 'deWeight', valueType: 'NUMBER' } };

describe('buildQuestionMapping', () => {
    it('keeps an aggregate mapping as is, ignoring the instance property', () => {
        expect(
            buildQuestionMapping(
                aggregateElement,
                'AGGREGATE',
                ORG_UNIT_IASO_FIELD,
            ),
        ).toBe(aggregateElement);
    });

    it('wraps a tracker mapping in a list, taking the answer from the form', () => {
        expect(
            buildQuestionMapping(facility, 'EVENT_TRACKER', VALUE_FROM_FORM),
        ).toEqual([facility]);
    });

    it('adds the instance org unit to an org unit element', () => {
        expect(
            buildQuestionMapping(
                facility,
                'EVENT_TRACKER',
                ORG_UNIT_IASO_FIELD,
            ),
        ).toEqual([{ ...facility, iaso_field: ORG_UNIT_IASO_FIELD }]);
    });

    it('ignores an instance property left selected for another value type', () => {
        expect(
            buildQuestionMapping(weight, 'EVENT_TRACKER', ORG_UNIT_IASO_FIELD),
        ).toEqual([weight]);
    });
});

describe('matchesDhis2Search', () => {
    const temperature = {
        id: 'ZO2YnMXpBPF',
        name: 'Body temperature',
        code: 'BE_TEMP',
    };

    it('matches the name, ignoring case', () => {
        expect(matchesDhis2Search(temperature, 'TEMPERATURE')).toBe(true);
    });

    it('matches the code, ignoring case', () => {
        expect(matchesDhis2Search(temperature, 'be_temp')).toBe(true);
    });

    it('matches the exact DHIS2 id, pasted with spaces around', () => {
        expect(matchesDhis2Search(temperature, ' ZO2YnMXpBPF ')).toBe(true);
    });

    it('does not match the id in another case nor a part of it', () => {
        expect(matchesDhis2Search(temperature, 'zo2ynmxpbpf')).toBe(false);
        expect(matchesDhis2Search(temperature, 'ZO2YnMX')).toBe(false);
    });

    it('does not match an unrelated text, with or without a code', () => {
        expect(matchesDhis2Search(temperature, 'weight')).toBe(false);
        expect(
            matchesDhis2Search({ id: 'deWeight', name: 'Weight' }, 'France'),
        ).toBe(false);
    });

    it('matches everything on an empty search', () => {
        expect(matchesDhis2Search(temperature)).toBe(true);
    });
});

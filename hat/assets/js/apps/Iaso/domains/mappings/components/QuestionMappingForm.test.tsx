import React from 'react';
import { act, fireEvent, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithThemeAndIntlProvider } from '../../../../../tests/helpers';
import { ORG_UNIT_IASO_FIELD, VALUE_FROM_FORM } from '../utils';
import QuestionMappingForm from './QuestionMappingForm';

const facility = {
    dataElement: {
        id: 'deFacility',
        name: 'Facility',
        valueType: 'ORGANISATION_UNIT',
    },
    programStage: 'stageBelgium',
};
const weight = {
    dataElement: { id: 'deWeight', name: 'Weight', valueType: 'NUMBER' },
    programStage: 'stageBelgium',
};

// the program as DHIS2 returns it to both program searches
const programBelgium = {
    id: 'programBelgium',
    programStages: [
        {
            id: 'stageBelgium',
            name: 'Visit',
            programStageDataElements: [
                {
                    dataElement: {
                        id: 'deTemperature',
                        name: 'Body temperature',
                        valueType: 'NUMBER',
                        categoryCombo: {
                            categoryOptionCombos: [{ id: 'coc' }],
                        },
                    },
                },
            ],
        },
    ],
    programTrackedEntityAttributes: [
        {
            trackedEntityAttribute: {
                id: 'teaNationalId',
                name: 'National id',
                valueType: 'TEXT',
            },
        },
    ],
};

// no DHIS2 call: shows which search is offered and proposes fixed targets
vi.mock('./Dhis2SearchComponent', () => ({
    default: ({
        label,
        onChange,
        mapOptions,
    }: {
        label: string;
        onChange: (name: string, value: Record<string, any> | null) => void;
        mapOptions: (options: any[], input?: string) => any[];
    }) => (
        <div>
            {label}
            {['deTemperature', 'teaNationalId'].map(uid => (
                <button
                    key={uid}
                    type="button"
                    onClick={() =>
                        onChange(
                            'de',
                            mapOptions([programBelgium], uid)[0] ?? null,
                        )
                    }
                >
                    {`search ${uid}`}
                </button>
            ))}
            <button type="button" onClick={() => onChange('de', facility)}>
                propose facility
            </button>
            <button type="button" onClick={() => onChange('de', weight)}>
                propose weight
            </button>
            <button type="button" onClick={() => onChange('de', null)}>
                clear search
            </button>
        </div>
    ),
}));

const mappingVersion = {
    mapping: { mapping_type: 'EVENT_TRACKER', data_source: { id: 1 } },
    derivate_settings: { program_id: 'programBelgium' },
    question_mappings: {},
};

const householdRepeat = { name: 'household', type: 'repeat' };

const renderForm = ({
    question = { name: 'age', type: 'integer' } as Record<string, any>,
    indexedQuestions = {},
} = {}) => {
    const onConfirmedQuestionMapping = vi.fn();
    renderWithThemeAndIntlProvider(
        <QuestionMappingForm
            mapping={mappingVersion}
            mappingVersion={mappingVersion}
            question={question}
            indexedQuestions={indexedQuestions}
            onConfirmedQuestionMapping={onConfirmedQuestionMapping}
            onUnmapQuestionMapping={vi.fn()}
            onNeverMapQuestionMapping={vi.fn()}
            fieldTypeOptions={[
                { value: 'dataElement', label: 'Program data element' },
                {
                    value: 'trackedEntityAttribute',
                    label: 'Tracked Entity Attribute',
                },
            ]}
            fieldOptions={[
                { value: VALUE_FROM_FORM, label: 'Value from the form' },
                { value: ORG_UNIT_IASO_FIELD, label: 'Org unit' },
            ]}
        />,
    );
    return onConfirmedQuestionMapping;
};

// passed with each confirmed mapping, clears the proposal once saved
const savedCallback = { onSuccess: expect.any(Function) };

const proposedMapping = () => screen.queryByText('Proposed mapping');

const chooseOption = (combobox: HTMLElement, option: string) => {
    fireEvent.mouseDown(combobox);
    fireEvent.click(within(screen.getByRole('listbox')).getByText(option));
};

describe('QuestionMappingForm for a tracker', () => {
    it('selects the first field type', () => {
        renderForm();
        expect(screen.getByRole('combobox')).toHaveValue(
            'Program data element',
        );
        expect(screen.queryByText(/Value not found/)).toBeNull();
        expect(
            screen.getByText(/Search for tracker data element/),
        ).toBeInTheDocument();
    });

    it('offers the tracked entity attribute search once chosen', () => {
        renderForm();
        chooseOption(screen.getByRole('combobox'), 'Tracked Entity Attribute');
        expect(screen.getByRole('combobox')).toHaveValue(
            'Tracked Entity Attribute',
        );
        expect(
            screen.getByText(/Search for tracked entity type attribute/),
        ).toBeInTheDocument();
        expect(
            screen.queryByText(/Search for tracker data element/),
        ).toBeNull();
    });

    it('fills an org unit element with the instance org unit when asked', () => {
        const onConfirmed = renderForm();
        fireEvent.click(screen.getByText('propose facility'));
        const [, iasoField] = screen.getAllByRole('combobox');
        expect(iasoField).toHaveValue('Value from the form');
        chooseOption(iasoField, 'Org unit');
        fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
        expect(onConfirmed).toHaveBeenCalledWith(
            [{ ...facility, iaso_field: ORG_UNIT_IASO_FIELD }],
            savedCallback,
        );
    });

    it('takes the answer of an org unit element by default', () => {
        const onConfirmed = renderForm();
        fireEvent.click(screen.getByText('propose facility'));
        fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
        expect(onConfirmed).toHaveBeenCalledWith([facility], savedCallback);
    });

    it('does not offer the instance property for another value type', () => {
        const onConfirmed = renderForm();
        fireEvent.click(screen.getByText('propose facility'));
        chooseOption(screen.getAllByRole('combobox')[1], 'Org unit');
        fireEvent.click(screen.getByText('propose weight'));
        expect(screen.getAllByRole('combobox')).toHaveLength(1);
        fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
        expect(onConfirmed).toHaveBeenCalledWith([weight], savedCallback);
    });

    it('clears the proposed mapping once the confirmed one is saved', () => {
        const onConfirmed = renderForm();
        fireEvent.click(screen.getByText('propose weight'));
        fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
        expect(proposedMapping()).toBeInTheDocument();

        act(() => onConfirmed.mock.calls[0][1].onSuccess());

        expect(proposedMapping()).not.toBeInTheDocument();
        expect(screen.queryByRole('button', { name: 'Confirm' })).toBeNull();
    });

    it('finds a program data element by its DHIS2 id', () => {
        const onConfirmed = renderForm();
        fireEvent.click(screen.getByText('search deTemperature'));
        fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
        expect(onConfirmed).toHaveBeenCalledWith(
            [
                expect.objectContaining({
                    dataElement: expect.objectContaining({
                        id: 'deTemperature',
                    }),
                    programStage: 'stageBelgium',
                }),
            ],
            savedCallback,
        );
    });

    it('finds a tracked entity attribute by its DHIS2 id', () => {
        const onConfirmed = renderForm();
        chooseOption(screen.getByRole('combobox'), 'Tracked Entity Attribute');
        fireEvent.click(screen.getByText('search teaNationalId'));
        fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
        expect(onConfirmed).toHaveBeenCalledWith(
            [
                expect.objectContaining({
                    trackedEntityAttribute: expect.objectContaining({
                        id: 'teaNationalId',
                    }),
                }),
            ],
            savedCallback,
        );
    });

    it('drops the proposed mapping of a repeat group question when the search is cleared', () => {
        renderForm({
            question: { name: 'age', type: 'integer', path: ['household'] },
            indexedQuestions: { household: householdRepeat },
        });
        fireEvent.click(screen.getByText('propose weight'));
        expect(proposedMapping()).toBeInTheDocument();

        fireEvent.click(screen.getByText('clear search'));

        expect(proposedMapping()).not.toBeInTheDocument();
    });
});

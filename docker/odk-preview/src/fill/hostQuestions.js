import { createApp } from 'vue';
import BarcodeScanButton from './BarcodeScanButton.vue';
import OrgUnitPicker from './OrgUnitPicker.vue';

/*
 * Questions web-forms can't answer in a browser and the page answers itself, without forking web-forms:
 * - org unit pickers (intent groups the mobile app fills): a search box fills the group's fields
 * - barcode questions (a text input in web-forms): a scan button (camera or picture) fills the input
 *
 * The page and web-forms share the Vue app: a global mixin sees the engine node each web-forms FormGroup /
 * InputControl component receives, and mounts our component next to it. It relies on these two component names
 * and their `node` prop: tests/e2e checks after each web-forms upgrade.
 */

const config = { apiUrl: '', pickers: new Map(), pickerFields: new Set(), barcodes: new Set() };

/** Repeat positions removed: /data/site[2]/ou -> /data/site/ou, as the form's binds name it */
export const withoutPositions = reference => reference.replace(/\[\d+\]/g, '');

export const configureHostQuestions = ({ apiUrl, definition }) => {
    config.apiUrl = apiUrl;
    config.pickers = new Map(definition.org_unit_pickers.map(picker => [picker.ref, picker]));
    config.pickerFields = new Set(
        definition.org_unit_pickers.flatMap(picker =>
            Object.values(picker.fields).map(question => `${picker.ref}/${question}`),
        ),
    );
    config.barcodes = new Set(definition.barcode_questions);
};

const questionContainer = node => document.getElementById(`${node.nodeId}_container`);

const mountNextTo = (component, element, props, position) => {
    const host = document.createElement('div');
    host.className = 'iaso-host-question';
    element.insertAdjacentElement(position, host);
    const app = createApp(component, props);
    app.mount(host);
    return () => {
        app.unmount();
        host.remove();
    };
};

export const hostQuestionsMixin = {
    mounted() {
        const name = this.$options.__name;
        const node = this.$props?.node;
        if (!node?.currentState?.reference || (name !== 'FormGroup' && name !== 'InputControl')) {
            return;
        }
        const reference = withoutPositions(node.currentState.reference);
        if (name === 'FormGroup' && config.pickers.has(reference) && this.$el instanceof Element) {
            // inside the group's panel, above its questions
            const groupContent = this.$el.querySelector('.p-panel-content') ?? this.$el;
            this.iasoUnmount = mountNextTo(
                OrgUnitPicker,
                groupContent,
                { node, picker: config.pickers.get(reference), apiUrl: config.apiUrl },
                'afterbegin',
            );
        }
        if (name !== 'InputControl') {
            return;
        }
        const container = questionContainer(node);
        if (container == null) {
            return;
        }
        if (config.pickerFields.has(reference)) {
            // filled by the picker only, as on mobile (the server checks the org unit on submit)
            container.querySelectorAll('input').forEach(input => input.setAttribute('readonly', ''));
        }
        if (config.barcodes.has(reference)) {
            this.iasoUnmount = mountNextTo(BarcodeScanButton, container, { node }, 'beforeend');
        }
    },
    beforeUnmount() {
        this.iasoUnmount?.();
    },
};

<template>
    <div class="iaso-picker">
        <div ref="pickerElement" />
        <p v-if="message" class="iaso-picker-message">{{ message }}</p>
    </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { loadOrgUnitPicker } from './orgUnitPickerBundle.js';

/*
 * The dashboard's org unit picker (search + drill-down tree) for an intent group: the picked org unit fills the
 * group's fields as the mobile app does (map='id:...;name:...;path:...').
 */
const props = defineProps({
    node: { type: Object, required: true }, // the intent group of the engine
    picker: { type: Object, required: true }, // {ref, fields: {id|name|path: question}, allowed_type_ids}
    apiUrl: { type: String, required: true },
});

const pickerElement = ref(null);
const message = ref(null);
let unmountPicker = null;
let unmounted = false;

const orgUnitsUrl = `${props.apiUrl}orgunits/`;

const child = question =>
    props.node.currentState.children.find(node => node.currentState.reference.endsWith(`/${question}`));

const fieldValue = key => child(props.picker.fields[key])?.currentState.value;

const fetchOrgUnit = async id => {
    const response = await fetch(`${orgUnitsUrl}${id}/`);
    if (!response.ok) {
        throw new Error(response.statusText);
    }
    return response.json();
};

// Belgium / Antwerp / Berchem health centre, from the nested parents
const pathOf = orgUnit => {
    const names = [];
    for (let current = orgUnit; current; current = current.parent) {
        names.unshift(current.name);
    }
    return names.join(' / ');
};

const setFields = orgUnit => {
    const values = orgUnit ? { id: String(orgUnit.id), name: orgUnit.name, path: pathOf(orgUnit) } : {};
    Object.entries(props.picker.fields).forEach(([key, question]) => {
        child(question)?.setValue(values[key] ?? '');
    });
};

const handleChange = async picked => {
    message.value = null;
    if (!picked) {
        setFields(null);
        return;
    }
    try {
        setFields(await fetchOrgUnit(picked.id)); // with its ancestors, for the path
    } catch (error) {
        message.value = `Cannot read this org unit: ${error.message}`;
    }
};

onMounted(async () => {
    try {
        const picker = await loadOrgUnitPicker();
        // editing a submission: start from the org unit it already has
        const currentId = fieldValue('id');
        const initialSelection = currentId ? await fetchOrgUnit(currentId).catch(() => undefined) : undefined;
        if (unmounted) {
            return;
        }
        unmountPicker = picker.mount(pickerElement.value, {
            apiUrl: orgUnitsUrl,
            label: props.node.currentState.label?.asString || 'Org unit',
            allowedTypeIds: props.picker.allowed_type_ids,
            required: Object.values(props.picker.fields).some(question => child(question)?.currentState.required),
            initialSelection,
            onChange: handleChange,
        });
    } catch (error) {
        message.value = error.message;
    }
});

onBeforeUnmount(() => {
    unmounted = true;
    unmountPicker?.();
});
</script>

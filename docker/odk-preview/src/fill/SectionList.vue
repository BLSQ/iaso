<template>
    <ol class="iaso-sections">
        <li
            v-for="(section, index) in sections"
            :key="index"
            :class="[sectionState(section), { current: index === current }]"
        >
            <button type="button" @click="$emit('jump', index)">
                <span class="dot" aria-hidden="true">{{ sectionState(section) === 'done' ? '✓' : index + 1 }}</span>
                <span class="name" :title="section.title">{{ section.title }}</span>
                <span v-if="section.required" class="count">{{ section.answered }}/{{ section.required }}</span>
            </button>
        </li>
    </ol>
</template>

<script setup>
import { sectionState } from './formSections.js';

defineProps({
    sections: { type: Array, required: true },
    current: { type: Number, required: true },
});
defineEmits(['jump']);
</script>

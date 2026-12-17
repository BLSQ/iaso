<template>
    <div class="iaso-page">
        <header class="iaso-appbar">
            <img v-if="logoUrl" class="logo" :src="logoUrl" :alt="appTitle" />
            <span class="title">{{ definition?.title || appTitle }}</span>
            <span v-if="definition?.is_preview" class="chip">Web-forms preview</span>
        </header>

        <div class="iaso-layout" :class="{ 'with-sections': showForm && sections.length }">
            <aside v-if="showForm && sections.length" class="iaso-toc iaso-paper" aria-label="Sections of the form">
                <p class="iaso-overline">Sections</p>
                <SectionList :sections="sections" :current="current" @jump="jumpTo" />
            </aside>

            <main class="iaso-main">
                <div v-if="error" class="iaso-alert error">{{ error }}</div>
                <div v-else-if="submitted" class="iaso-alert success">Thank you, your answers have been saved.</div>
                <div v-else-if="!definition" class="iaso-alert info">Loading form...</div>
                <div v-if="showForm && definition.is_preview" class="iaso-alert info">
                    <strong>Feature preview:</strong> you are filling this form with ODK web-forms, the other users
                    of your account still use Enketo. Please report anything that doesn't behave as with Enketo.
                </div>
                <div v-if="showForm && definition.version_mismatch" class="iaso-alert warning">
                    This submission was made with form version
                    {{ definition.version_mismatch.submission_version }} and is opened with version
                    {{ definition.version_mismatch.form_version }}: answers to questions removed, renamed or moved
                    since will be lost when you send.
                </div>

                <div v-if="showForm && sections.length" class="iaso-progress iaso-paper" role="status">
                    <button
                        type="button"
                        class="where"
                        :aria-expanded="sectionsOpen"
                        @click="sectionsOpen = !sectionsOpen"
                    >
                        <span class="step">{{ current + 1 }}/{{ sections.length }}</span>
                        <span class="name">{{ sections[current]?.title }}</span>
                        <span class="chevron" aria-hidden="true">▾</span>
                    </button>
                    <div v-if="required" class="meter" :title="`${answered} / ${required} required questions answered`">
                        <span :style="{ width: `${percent}%` }"></span>
                    </div>
                    <span v-if="required" class="figures"><strong>{{ answered }}</strong> / {{ required }} required · {{ percent }} %</span>
                    <SectionList
                        v-if="sectionsOpen"
                        class="where-list"
                        :sections="sections"
                        :current="current"
                        @jump="jumpFromBar"
                    />
                </div>

                <div v-if="showForm" ref="formRoot" class="iaso-form">
                    <OdkWebForm
                        :form-xml="definition.form_xml"
                        :fetch-form-attachment="fetchFormAttachment"
                        :edit-instance="editInstance"
                        @submit="handleSubmit"
                    />
                </div>
            </main>
        </div>
    </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { OdkWebForm } from '@getodk/web-forms';
import { useFormSections } from './formSections.js';
import { configureHostQuestions } from './hostQuestions.js';
import SectionList from './SectionList.vue';

const props = defineProps({
    apiUrl: { type: String, required: true },
    appTitle: { type: String, default: 'IASO' },
    logoUrl: { type: String, default: '' },
});

const definition = ref(null);
const editInstance = ref(null);
const error = ref(null);
const submitted = ref(false);
const showForm = computed(() => Boolean(definition.value) && !error.value && !submitted.value);

// section overview: the form's groups, with their required questions answered
const formRoot = ref(null);
const sectionsOpen = ref(false);
const { sections, current, jumpTo } = useFormSections(formRoot);
const required = computed(() => sections.value.reduce((total, section) => total + section.required, 0));
const answered = computed(() => sections.value.reduce((total, section) => total + section.answered, 0));
const percent = computed(() => (required.value ? Math.round((100 * answered.value) / required.value) : 0));
const jumpFromBar = index => {
    sectionsOpen.value = false;
    jumpTo(index);
};

const fileName = url => decodeURIComponent(String(url).split('/').pop());

// jr://images/logo.png, jr://file/villages.csv... are proxied by Iaso: same origin, no S3 CORS
const fetchFormAttachment = url =>
    fetch(`${props.apiUrl}attachments/${encodeURIComponent(fileName(url))}`);

const readErrorMessage = async response => {
    try {
        const body = await response.json();
        return body.detail || body.error || body.export_error || response.statusText;
    } catch {
        return response.statusText;
    }
};

const handleSubmit = async (payload, callback) => {
    const response = await fetch(`${props.apiUrl}submission/`, {
        method: 'POST',
        body: payload.data[0], // FormData: xml_submission_file + attachments
    });
    if (!response.ok && response.status !== 409) {
        error.value = `Submission failed: ${await readErrorMessage(response)}`;
        return;
    }
    const result = await response.json();
    callback({ status: 'success' });
    if (response.status === 409) {
        // saved, but the export to DHIS2 (to_export) or a duplicate check failed
        error.value = result.export_error
            ? `Saved, but the export to DHIS2 failed: ${result.export_error}`
            : result.error;
        return;
    }
    if (result.return_url) {
        window.location.href = result.return_url;
    } else {
        submitted.value = true;
    }
};

onMounted(async () => {
    const response = await fetch(props.apiUrl);
    if (!response.ok) {
        error.value = await readErrorMessage(response);
        return;
    }
    const body = await response.json();
    document.title = body.title;
    if (body.is_edit) {
        editInstance.value = {
            resolveInstance: () => body.instance_xml,
            attachmentFileNames: body.instance_files,
            resolveAttachment: name =>
                fetch(`${props.apiUrl}instance_files/${encodeURIComponent(name)}`),
        };
    }
    configureHostQuestions({ apiUrl: props.apiUrl, definition: body });
    definition.value = body;
});
</script>

<style>
/* IASO look: theme colours from Django (--iaso-primary / --iaso-secondary / --iaso-background), MUI-like papers,
   alerts and type. Section overview ported from odk-cli's fake submissions page. */
:root {
    --iaso-ink: rgb(0 0 0 / 87%);
    --iaso-muted: rgb(0 0 0 / 60%);
    --iaso-line: rgb(0 0 0 / 12%);
    --iaso-hover: rgb(0 0 0 / 4%);
    --iaso-selected: color-mix(in srgb, var(--iaso-primary, #192041) 10%, #fff);
}

body {
    margin: 0;
    background: var(--iaso-background, #edf1f4);
    color: var(--iaso-ink);
    font-family: Roboto, Helvetica, Arial, sans-serif;
    font-size: 14px;
    line-height: 1.43;
}

.iaso-paper {
    background: #fff;
    border-radius: 4px;
    box-shadow:
        0 2px 1px -1px rgb(0 0 0 / 20%),
        0 1px 1px 0 rgb(0 0 0 / 14%),
        0 1px 3px 0 rgb(0 0 0 / 12%);
}

.iaso-overline {
    margin: 0 8px 8px;
    color: var(--iaso-muted);
    font-size: 12px;
    font-weight: 500;
    letter-spacing: 0.08em;
    text-transform: uppercase;
}

/* top bar, as the dashboard's */
.iaso-appbar {
    position: relative;
    z-index: 30;
    display: flex;
    align-items: center;
    gap: 16px;
    min-height: 64px;
    padding: 0 24px;
    background: var(--iaso-primary, #192041);
    color: #fff;
    box-shadow:
        0 2px 4px -1px rgb(0 0 0 / 20%),
        0 4px 5px 0 rgb(0 0 0 / 14%),
        0 1px 10px 0 rgb(0 0 0 / 12%);
}

.iaso-appbar .logo {
    height: 36px;
    padding: 4px 8px;
    border-radius: 4px;
    background: #fff; /* the logos are made for a light background */
}

.iaso-appbar .title {
    overflow: hidden;
    font-size: 20px;
    font-weight: 500;
    white-space: nowrap;
    text-overflow: ellipsis;
}

.iaso-appbar .chip {
    margin-left: auto;
    padding: 3px 10px;
    border-radius: 16px;
    background: var(--iaso-secondary, #ffc200);
    color: rgb(0 0 0 / 87%);
    font-size: 13px;
    font-weight: 500;
    white-space: nowrap;
}

/* layout: sections on the left on wide screens, the form in the middle */
.iaso-layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
    max-width: 1100px;
    margin: 0 auto;
    padding: 24px;
    align-items: start;
}

.iaso-layout.with-sections {
    max-width: 1340px;
    grid-template-columns: minmax(0, 260px) minmax(0, 1fr);
}

.iaso-main {
    display: grid;
    gap: 16px;
    min-width: 0;
}

.iaso-toc {
    position: sticky;
    top: 24px;
    max-height: calc(100vh - 48px);
    padding: 16px 8px;
    overflow-y: auto;
    scrollbar-width: thin;
}

@media (width <= 1023px) {
    .iaso-layout.with-sections {
        grid-template-columns: minmax(0, 1fr);
    }

    .iaso-toc {
        display: none;
    }
}

@media (width <= 600px) {
    .iaso-layout {
        padding: 12px;
    }
}

/* section list (left panel and the bar's drop-down) */
.iaso-sections {
    display: grid;
    gap: 2px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.iaso-sections button {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    padding: 8px 10px;
    border: 0;
    border-radius: 4px;
    background: none;
    color: var(--iaso-ink);
    font: inherit;
    text-align: left;
    cursor: pointer;
}

.iaso-sections button:hover {
    background: var(--iaso-hover);
}

.iaso-sections li.current button {
    background: var(--iaso-selected);
    color: var(--iaso-primary, #192041);
    font-weight: 500;
}

.iaso-sections .name {
    display: -webkit-box;
    flex: 1;
    overflow: hidden;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
}

.iaso-sections .count {
    color: var(--iaso-muted);
    font-size: 12px;
    font-variant-numeric: tabular-nums;
}

.iaso-sections .dot {
    display: grid;
    flex: none;
    place-items: center;
    width: 24px;
    height: 24px;
    border-radius: 50%;
    background: rgb(0 0 0 / 8%);
    color: var(--iaso-muted);
    font-size: 12px;
    font-weight: 500;
}

.iaso-sections li.partial .dot {
    background: #fff;
    color: var(--iaso-primary, #192041);
    box-shadow: inset 0 0 0 2px var(--iaso-primary, #192041);
}

.iaso-sections li.done .dot {
    background: var(--iaso-primary, #192041);
    color: #fff;
}

/* progress bar, sticky above the form */
.iaso-progress {
    position: sticky;
    top: 0;
    z-index: 20;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 16px;
    padding: 10px 16px;
    border-radius: 0 0 4px 4px;
}

.iaso-progress .where {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
    padding: 4px 0;
    border: 0;
    background: none;
    color: var(--iaso-ink);
    font: inherit;
    cursor: pointer;
}

.iaso-progress .step {
    padding: 2px 10px;
    border-radius: 16px;
    background: var(--iaso-selected);
    color: var(--iaso-primary, #192041);
    font-size: 12px;
    font-weight: 500;
    font-variant-numeric: tabular-nums;
}

.iaso-progress .where .name {
    max-width: 360px;
    overflow: hidden;
    font-weight: 500;
    white-space: nowrap;
    text-overflow: ellipsis;
}

.iaso-progress .chevron {
    color: var(--iaso-muted);
    font-size: 12px;
}

.iaso-progress .meter {
    flex: 1;
    min-width: 120px;
    height: 6px;
    overflow: hidden;
    border-radius: 3px;
    background: color-mix(in srgb, var(--iaso-primary, #192041) 15%, #fff);
}

.iaso-progress .meter span {
    display: block;
    height: 100%;
    background: var(--iaso-primary, #192041);
    transition: width 0.25s;
}

.iaso-progress .figures {
    color: var(--iaso-muted);
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
}

.iaso-progress .figures strong {
    color: var(--iaso-ink);
}

.iaso-progress .where-list {
    flex-basis: 100%;
    max-height: 60vh;
    padding-top: 8px;
    overflow: auto;
    border-top: 1px solid var(--iaso-line);
}

@media (width >= 1024px) {
    .iaso-progress .chevron {
        display: none;
    }

    .iaso-progress .where {
        pointer-events: none;
    }
}

/* the form */
/* web-forms draws its own cards: through its theme variables, keep them on the IASO background, with IASO's
   type, corners and primary colour */
.iaso-form {
    --odk-muted-background-color: transparent;
    --odk-font-family: Roboto, Helvetica, Arial, sans-serif;
    --odk-radius: 4px;
    --odk-max-form-width: 100%;
    --odk-primary-text-color: var(--iaso-primary, #192041);
    --odk-primary-border-color: var(--iaso-primary, #192041);
    --odk-primary-light-background-color: var(--iaso-selected);
    --odk-primary-lighter-background-color: color-mix(in srgb, var(--iaso-primary, #192041) 5%, #fff);
}

.iaso-form .odk-form {
    min-height: 0;
}

/* alerts, as MUI's standard Alert */
.iaso-alert {
    padding: 10px 16px;
    border-radius: 4px;
}

.iaso-alert.info {
    background: #e5f6fd;
    color: #014361;
}

.iaso-alert.success {
    background: #edf7ed;
    color: #1e4620;
}

.iaso-alert.warning {
    background: #fff4e5;
    color: #663c00;
}

.iaso-alert.error,
.iaso-webforms-error {
    background: #fdeded;
    color: #5f2120;
}

.iaso-webforms-error {
    max-width: 40rem;
    margin: 2rem auto;
    padding: 10px 16px;
    border-radius: 4px;
    font-family: Roboto, Helvetica, Arial, sans-serif;
}

/* host questions (org unit picker, barcode scan) */
.iaso-button {
    display: inline-block;
    margin: 0.5rem 0.5rem 0.5rem 0;
    padding: 6px 16px;
    border: 1px solid var(--iaso-primary, #192041);
    border-radius: 4px;
    background: var(--iaso-primary, #192041);
    color: #fff;
    font: inherit;
    font-weight: 500;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    cursor: pointer;
}

.iaso-button.secondary {
    background: #fff;
    color: var(--iaso-primary, #192041);
}

.iaso-button:disabled {
    opacity: 0.5;
    cursor: default;
}

.iaso-dialog-backdrop {
    position: fixed;
    inset: 0;
    z-index: 1000;
    display: flex;
    align-items: center;
    justify-content: center;
    background: rgb(0 0 0 / 50%);
}

.iaso-dialog {
    width: min(32rem, 92vw);
    padding: 16px 24px;
    border-radius: 4px;
    background: #fff;
}

.iaso-scan-video {
    width: 100%;
    max-height: 60vh;
    background: #000;
}

.iaso-scan-message,
.iaso-picker-message {
    color: #663c00;
}

.iaso-picker {
    margin-bottom: 1rem;
}
</style>

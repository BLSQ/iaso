<template>
    <div v-if="error" class="iaso-webforms-message error">{{ error }}</div>
    <div v-else-if="submitted" class="iaso-webforms-message">
        Thank you, your answers have been saved.
    </div>
    <div v-else-if="!definition" class="iaso-webforms-message">Loading form...</div>
    <div v-if="definition?.is_preview && !error && !submitted" class="iaso-webforms-preview">
        <strong>Feature preview:</strong> you are filling this form with ODK web-forms, the other users of
        your account still use Enketo. Please report anything that doesn't behave as with Enketo.
    </div>
    <div v-if="definition?.version_mismatch && !error && !submitted" class="iaso-webforms-warning">
        This submission was made with form version
        {{ definition.version_mismatch.submission_version }} and is opened with version
        {{ definition.version_mismatch.form_version }}: answers to questions removed, renamed or
        moved since will be lost when you send.
    </div>
    <OdkWebForm
        v-if="definition && !error && !submitted"
        :form-xml="definition.form_xml"
        :fetch-form-attachment="fetchFormAttachment"
        :edit-instance="editInstance"
        @submit="handleSubmit"
    />
</template>

<script setup>
import { onMounted, ref } from 'vue';
import { OdkWebForm } from '@getodk/web-forms';
import { configureHostQuestions } from './hostQuestions.js';

const props = defineProps({ apiUrl: { type: String, required: true } });

const definition = ref(null);
const editInstance = ref(null);
const error = ref(null);
const submitted = ref(false);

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
.iaso-webforms-message {
    font-family: sans-serif;
    margin: 2rem auto;
    max-width: 40rem;
    text-align: center;
}

.iaso-webforms-warning {
    font-family: sans-serif;
    margin: 1rem auto 0;
    max-width: 50rem;
    padding: 0.75rem 1rem;
    border-radius: 4px;
    background: #fff4e5;
    color: #663c00;
}

.iaso-button {
    display: inline-block;
    margin: 0.5rem 0.5rem 0.5rem 0;
    padding: 0.5rem 1rem;
    border: 1px solid #3e9fcc;
    border-radius: 6px;
    background: #3e9fcc;
    color: #fff;
    font: inherit;
    cursor: pointer;
}

.iaso-button.secondary {
    background: #fff;
    color: #3e9fcc;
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
    padding: 1rem;
    border-radius: 8px;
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

.iaso-webforms-preview {
    font-family: sans-serif;
    margin: 1rem auto 0;
    max-width: 50rem;
    padding: 0.75rem 1rem;
    border-radius: 4px;
    background: #e8f4fd;
    color: #0d3c61;
}

.iaso-webforms-message.error {
    color: #b00020;
}
</style>

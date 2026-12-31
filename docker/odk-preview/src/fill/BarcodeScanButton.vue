<template>
    <div class="iaso-scan">
        <button type="button" class="iaso-button" :disabled="node.currentState.readonly" @click="open">
            Scan a barcode / QR code
        </button>
        <div v-if="opened" class="iaso-dialog-backdrop" @click.self="close">
            <div class="iaso-dialog" role="dialog" aria-label="Scan a barcode">
                <video ref="video" class="iaso-scan-video" muted playsinline />
                <p v-if="message" class="iaso-scan-message">{{ message }}</p>
                <div class="iaso-dialog-actions">
                    <label class="iaso-button">
                        Use a picture
                        <input type="file" accept="image/*" hidden @change="decodePicture" />
                    </label>
                    <button type="button" class="iaso-button secondary" @click="close">Cancel</button>
                </div>
            </div>
        </div>
    </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, ref } from 'vue';

const props = defineProps({ node: { type: Object, required: true } });

const opened = ref(false);
const message = ref(null);
const video = ref(null);
let reader = null;

// zxing (~450 kB) only loaded when someone scans
const getReader = async () => {
    if (reader == null) {
        const { BrowserMultiFormatReader } = await import('@zxing/browser');
        reader = new BrowserMultiFormatReader();
    }
    return reader;
};
let controls = null;

const stopCamera = () => {
    controls?.stop();
    controls = null;
};

const close = () => {
    stopCamera();
    opened.value = false;
};

const answer = text => {
    props.node.setValue(text);
    close();
};

const open = async () => {
    opened.value = true;
    message.value = null;
    await nextTick();
    try {
        controls = await (await getReader()).decodeFromVideoDevice(undefined, video.value, result => {
            if (result) {
                answer(result.getText());
            }
        });
    } catch (error) {
        // no camera, permission refused, not https: a picture still works
        message.value = `Camera unavailable (${error.message}), use a picture instead.`;
    }
};

const decodePicture = async event => {
    const [file] = event.target.files;
    event.target.value = '';
    if (!file) {
        return;
    }
    const url = URL.createObjectURL(file);
    try {
        answer((await (await getReader()).decodeFromImageUrl(url)).getText());
    } catch {
        message.value = 'No barcode found in this picture.';
    } finally {
        URL.revokeObjectURL(url);
    }
};

onBeforeUnmount(stopCamera);
</script>

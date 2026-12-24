import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

// Standalone page to fill / edit a submission (replacement of Enketo), served by Django at /webforms/<token>/.
// One ES module with fixed names, so the Django template can reference it (web-forms uses top-level await,
// so no classic script). Static files on a CDN must then send CORS headers.
export default defineConfig({
    plugins: [vue()],
    base: './', // lazy chunks (map, drawing widgets) load next to fill.js, wherever STATIC_URL is
    build: {
        target: 'es2022',
        outDir: '../../iaso/static/odk-webforms',
        emptyOutDir: true,
        cssCodeSplit: false,
        rollupOptions: {
            input: 'src/fill/main.js',
            output: {
                chunkFileNames: 'chunks/[name]-[hash].js',
                entryFileNames: 'fill.js',
                assetFileNames: asset => (asset.name?.endsWith('.css') ? 'fill.css' : '[name][extname]'),
            },
        },
    },
});

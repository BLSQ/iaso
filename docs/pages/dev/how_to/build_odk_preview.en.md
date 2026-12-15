# Building the ODK Web Forms preview

The Form AI uses a small standalone Vue 3 application to render live ODK form previews. It is built with Vite and its compiled output is committed to `iaso/static/odk-preview/` so it is served directly by Django as static files — no separate service is required.

You only need to rebuild it when updating `@getodk/web-forms` or making changes to the Vue app source in `docker/odk-preview/`.

## Prerequisites

- Node.js 24 (required by `@getodk/web-forms` 1.x; the Docker image uses `node:24-alpine`)
- npm

## Build

```bash
cd docker/odk-preview
npm ci
npm run build
```

The build writes its output to `iaso/static/odk-preview/` (configured in `vite.config.js`). Commit the result:

```bash
git add iaso/static/odk-preview/
git commit -m "rebuild odk-preview bundle"
```

## Run locally (dev server)

During development of the Vue app itself you can run the Vite dev server instead of rebuilding on every change:

```bash
cd docker/odk-preview
npm ci
npm run dev
```

The dev server starts on port 8009. To point the Form AI iframe at it instead of the committed static bundle, temporarily change the iframe `src` in `hat/assets/js/apps/Iaso/domains/formAI/components/FormPreview.tsx`:

```tsx
src="http://localhost:8009/"
```

Remember to revert this change before committing.

## Customisations

The preview is the stock `OdkWebForm` component with a few additions in `docker/odk-preview/`:

- **Loading a form** (`src/App.vue`): the form comes either from a `postMessage` sent by `FormPreview.tsx` (`load-form-xml` with the XML, or `load-form-url`) or from a `?url=` query parameter. Attachments are fetched by URL through `fetch-form-attachment`.
- **Submit disabled** (`src/App.vue` styles): submissions from the preview are not supported, so the Send button is greyed out and not clickable. Hovering the footer shows a tooltip whose text is sent by `FormPreview.tsx` as `submitDisabledMessage` (with a default in `App.vue`). The `odk-submit` message posted on submit is currently ignored by `FormPreview.tsx`.
- **Footer kept at the bottom** (`src/App.vue` styles): Web Forms puts Next / Back / Send right after the questions, so they move with each page's height. The form wrapper is made at least one screen tall and the footer is sticky, with a border and shadow above it. As a result "Powered by ODK" is below the fold.
- **`crypto.randomUUID` polyfill** (`index.html`): needed when the page is not served over HTTPS (non-secure context).
- **Relative asset paths** (`base: './'` in `vite.config.js`): the bundle works under any `STATIC_URL`.

The styles rely on Web Forms' internal class names, which change between versions (1.0 renamed the footer from `.footer` to `.form-footer` and added the pagination buttons to it). After updating `@getodk/web-forms`, check in the preview that:

- the selectors in `App.vue` (`.form-wrapper`, `.form-footer`, `.align-right`, `.p-button-outlined`) still exist;
- on a single-page form, Send is greyed out and shows the tooltip;
- on a form with `style: pages` in the XLSForm settings, Next and Back work, and on the last page Send is greyed out;
- the footer stays at the bottom of the iframe on both short and long pages.

## Updating `@getodk/web-forms`

`package.json` pins `@getodk/web-forms` to a 1.x range. Since 1.0 the package is released from [getodk/central-frontend](https://github.com/getodk/central-frontend/blob/master/packages/web-forms/CHANGELOG.md); check its changelog for changes to the `OdkWebForm` props, events and CSS classes. After an update, go through the checklist in [Customisations](#customisations).

```bash
cd docker/odk-preview
npm install @getodk/web-forms@<version>
npm run build
git add package.json package-lock.json ../../iaso/static/odk-preview/
git commit -m "update @getodk/web-forms to <version>"
```

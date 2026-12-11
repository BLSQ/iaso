/*
 * The dashboard's org unit picker is a React bundle built by the dashboard's Vite (hat/assets/js/webformsOrgUnitPicker.tsx).
 * The page template renders its tags inside an inert <template>: they're only added when a form has an org unit
 * picker, one script after the other (the shared `common` bundle must run first).
 */
let loading = null;

const addTag = tag =>
    new Promise((resolve, reject) => {
        const element = document.createElement(tag.tagName.toLowerCase());
        [...tag.attributes].forEach(attribute => element.setAttribute(attribute.name, attribute.value));
        if (element.tagName === 'SCRIPT' && element.src) {
            element.addEventListener('load', resolve);
            element.addEventListener('error', () => reject(new Error(`Cannot load ${element.src}`)));
        } else {
            element.textContent = tag.textContent;
            resolve();
        }
        document.head.appendChild(element);
    });

export const loadOrgUnitPicker = () => {
    loading ??= (async () => {
        const template = document.getElementById('iaso-org-unit-picker-bundle');
        for (const tag of template?.content.querySelectorAll('link, script') ?? []) {
            await addTag(tag);
        }
        if (!window.iasoOrgUnitPicker) {
            throw new Error('The org unit picker is not available');
        }
        return window.iasoOrgUnitPicker;
    })();
    return loading;
};

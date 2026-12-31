// Section overview of the form being filled, read from what ODK Web Forms renders (ported from odk-cli's fake
// submissions page): a top-level group is a `.p-panel`, a required question a `.question-container` with a
// `label.required`, answered when something is checked, typed, chosen or located.
import { onBeforeUnmount, ref, watch } from 'vue';

const OFFSET = 120; // px under the top of the window where a section counts as the current one

function isAnswered(question) {
    if (question.querySelector('input:checked')) return true;
    for (const input of question.querySelectorAll('input, textarea')) {
        if (!['radio', 'checkbox', 'hidden'].includes(input.type) && input.value.trim() !== '') return true;
    }
    const select = question.querySelector('.p-select-label, .p-dropdown-label');
    if (select && !select.classList.contains('p-placeholder')) return true;
    return /-?\d{1,3}\.\d{3,}/.test(question.querySelector('.geopoint-value, .geo-value')?.textContent ?? '');
}

function countsOf(element) {
    const required = [...element.querySelectorAll('.question-container')].filter(question =>
        question.querySelector('label.required'),
    );
    return { required: required.length, answered: required.filter(isAnswered).length };
}

// Where the sections are: the form's top level, else inside its one group (a form wrapped in a single group)
function sectionsRoot(root) {
    let top = root?.querySelector('.form-questions > div');
    while (top) {
        const children = [...top.children].filter(
            element => element.matches('.p-panel, .question-container') || element.querySelector('.question-container'),
        );
        const inner =
            children.length === 1 &&
            children[0].matches('.p-panel') &&
            children[0].querySelector('.p-panel-content .p-panel');
        if (!inner) return top;
        top = inner.parentElement;
    }
    return top;
}

function sectionsOf(root) {
    const top = sectionsRoot(root);
    if (!top) return [];
    const sections = [];
    let loose = null; // questions outside any group, between groups
    for (const element of top.children) {
        if (element.classList.contains('p-panel')) {
            loose = null;
            const title = element.querySelector('.panel-title')?.textContent.trim() || 'Section';
            sections.push({ title, el: element, ...countsOf(element) });
        } else if (element.matches('.question-container') || element.querySelector('.question-container')) {
            if (!loose) {
                const title = sections.length ? 'Other questions' : 'Start';
                loose = { title, el: element, required: 0, answered: 0, loose: true };
                sections.push(loose);
            }
            const counts = countsOf(element);
            if (element.matches('.question-container') && element.querySelector('label.required')) {
                counts.required = 1;
                counts.answered = Number(isAnswered(element));
            }
            loose.required += counts.required;
            loose.answered += counts.answered;
        }
    }
    return sections.filter(section => !section.loose || section.required > 0);
}

export const sectionState = section => {
    if (section.required === 0) return 'none';
    if (section.answered === section.required) return 'done';
    return section.answered ? 'partial' : 'todo';
};

const openPanel = element =>
    element.querySelector(':scope > .p-panel-header button[aria-expanded="false"]')?.click();

/** Sections of the form rendered inside `rootRef`, the one on screen, and a way to jump to one. */
export function useFormSections(rootRef) {
    const sections = ref([]);
    const current = ref(0);
    let frame = 0;
    let observer = null;

    const updateCurrent = () => {
        let index = 0;
        sections.value.forEach((section, i) => {
            if (section.el.getBoundingClientRect().top <= OFFSET) index = i;
        });
        current.value = index;
    };

    const refresh = () => {
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(() => {
            sections.value = sectionsOf(rootRef.value);
            updateCurrent();
        });
    };

    const jumpTo = index => {
        const section = sections.value[index];
        if (!section) return;
        openPanel(section.el);
        const top = section.el.getBoundingClientRect().top + window.scrollY - OFFSET + 24;
        window.scrollTo({ top, behavior: 'smooth' });
    };

    const stop = () => {
        observer?.disconnect();
        rootRef.value?.removeEventListener('input', refresh);
        rootRef.value?.removeEventListener('change', refresh);
    };

    watch(
        rootRef,
        (root, previous) => {
            observer?.disconnect();
            previous?.removeEventListener('input', refresh);
            previous?.removeEventListener('change', refresh);
            if (!root) return;
            observer = new MutationObserver(refresh);
            observer.observe(root, {
                childList: true,
                subtree: true,
                attributes: true,
                attributeFilter: ['class', 'aria-checked', 'data-p-highlight'],
            });
            root.addEventListener('input', refresh);
            root.addEventListener('change', refresh);
            refresh();
        },
        { immediate: true },
    );
    window.addEventListener('scroll', updateCurrent, { passive: true });
    onBeforeUnmount(() => {
        stop();
        cancelAnimationFrame(frame);
        window.removeEventListener('scroll', updateCurrent);
    });

    return { sections, current, jumpTo };
}

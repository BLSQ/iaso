import { createApp } from 'vue';
import { webFormsPlugin } from '@getodk/web-forms';
import FillApp from './FillApp.vue';
import { hostQuestionsMixin } from './hostQuestions.js';

const root = document.getElementById('iaso-webforms');
const app = createApp(FillApp, { apiUrl: root.dataset.apiUrl });
app.use(webFormsPlugin);
app.mixin(hostQuestionsMixin);
app.mount(root);

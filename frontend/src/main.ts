import { createApp } from "vue";
import { createPinia } from "pinia";
import App from "./App.vue";
import router from "./router";
import { installVitePreloadErrorListener } from "@/core/utils/chunkRecovery";
import "./style.css";

installVitePreloadErrorListener();

const app = createApp(App);
app.use(createPinia());
app.use(router);
app.mount("#app");

import { createApp } from "vue";
import { createPinia } from "pinia";
import App from "./App.vue";
import router from "./router";
import { installVitePreloadErrorListener } from "@/core/utils/chunkRecovery";
import "./style.css";

installVitePreloadErrorListener();

async function bootstrap() {
  const enablePrototype =
    import.meta.env.DEV || import.meta.env.VITE_PROTOTYPE_MODE === "1";
  let attachBridge: (() => void) | null = null;

  if (enablePrototype && typeof window !== "undefined") {
    const params = new URLSearchParams(window.location.search);
    const isWorkbench = window.location.pathname === "/__prototype";
    const protoRequested =
      !isWorkbench &&
      (params.get("__proto") === "1" ||
        (() => {
          try {
            return window.sessionStorage.getItem("__sakamichi_proto") === "1";
          } catch {
            return false;
          }
        })());

    if (protoRequested) {
      const [mockMod, bridgeMod] = await Promise.all([
        import("@/prototype/mockInterceptor"),
        import("@/prototype/prototypeBridge"),
      ]);
      if (mockMod.isPrototypeRuntimeActive()) {
        mockMod.installPrototypeMocks();
        attachBridge = () => bridgeMod.installPrototypeBridge(router);
      }
    }
  }

  const app = createApp(App);
  app.use(createPinia());
  app.use(router);
  app.mount("#app");
  if (attachBridge) attachBridge();
}

void bootstrap();

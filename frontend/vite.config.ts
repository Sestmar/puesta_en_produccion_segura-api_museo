import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/**
 * API que usa la app móvil (`vite build --mode mobile`). Es pública: acaba
 * dentro del bundle. Para el emulador contra la API local se sobrescribe al
 * compilar: `VITE_API_URL=http://10.0.2.2:8001 npm run build:mobile`.
 */
const MOBILE_API_URL = "https://museo-api.37.187.219.34.sslip.io";

// Dev server on a fixed port so the API CORS allow-list can be configured once.
export default defineConfig(({ mode }) => {
  const isMobile = mode === "mobile";
  const mobileApiUrl = process.env.VITE_API_URL ?? MOBILE_API_URL;

  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
      },
    },
    define: isMobile
      ? { "import.meta.env.VITE_API_URL": JSON.stringify(mobileApiUrl) }
      : undefined,
    server: {
      port: 5173,
      strictPort: true,
    },
    preview: {
      port: 4173,
      strictPort: true,
    },
    build: {
      outDir: "dist",
      sourcemap: false,
    },
  };
});

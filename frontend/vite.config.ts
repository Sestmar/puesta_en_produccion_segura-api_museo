import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

/**
 * API que usa la app móvil (`vite build --mode mobile`). Es pública: acaba
 * dentro del bundle. Para el emulador contra la API local se sobrescribe al
 * compilar: `VITE_API_URL=http://10.0.2.2:8001 npm run build:mobile`.
 */
const MOBILE_API_URL = "https://museo-api.37.187.219.34.sslip.io";

/** Web pública, para los enlaces que se comparten desde la app. */
const MOBILE_WEB_URL = "https://museo.37.187.219.34.sslip.io";

/**
 * En el APK no hay nginx, así que la CSP de `security-headers.conf` no existe.
 * Este plugin la replica como <meta> y activa `viewport-fit=cover` (pantalla
 * completa con márgenes por `env(safe-area-inset-*)`). Solo actúa en el build
 * móvil: el index.html de la web no cambia.
 *
 * Diferencias con la cabecera de nginx: `frame-ancestors` no se admite en una
 * <meta> y se omite (el WebView no se puede incrustar en otra página).
 */
function mobileHtml(apiUrl: string): Plugin {
  const apiOrigin = new URL(apiUrl).origin;
  const csp = [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    `connect-src 'self' ${apiOrigin}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join("; ");

  return {
    name: "museo-mobile-html",
    transformIndexHtml(html) {
      return html
        .replace(
          'content="width=device-width, initial-scale=1.0"',
          'content="width=device-width, initial-scale=1.0, viewport-fit=cover"',
        )
        .replace(
          "<head>",
          `<head>\n    <meta http-equiv="Content-Security-Policy" content="${csp}" />`,
        );
    },
  };
}

// Dev server on a fixed port so the API CORS allow-list can be configured once.
export default defineConfig(({ mode }) => {
  const isMobile = mode === "mobile";
  const mobileApiUrl = process.env.VITE_API_URL ?? MOBILE_API_URL;

  return {
    plugins: [
      react(),
      tailwindcss(),
      ...(isMobile ? [mobileHtml(mobileApiUrl)] : []),
    ],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
      },
    },
    define: isMobile
      ? {
          "import.meta.env.VITE_API_URL": JSON.stringify(mobileApiUrl),
          "import.meta.env.VITE_WEB_URL": JSON.stringify(MOBILE_WEB_URL),
        }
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

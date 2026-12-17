import type { CapacitorConfig } from "@capacitor/cli";

/**
 * Configuración de la app móvil (Capacitor).
 *
 * CAP_LOCAL_API=1 permite tráfico HTTP en claro para hablar con la API local
 * desde el emulador (http://10.0.2.2:8001). Nunca se activa en el build que se
 * distribuye: en producción la API va siempre por HTTPS.
 */
const allowCleartext = process.env.CAP_LOCAL_API === "1";

const config: CapacitorConfig = {
  appId: "es.museo.app",
  appName: "Museo",
  webDir: "dist",
  server: {
    androidScheme: "https",
    cleartext: allowCleartext,
  },
  plugins: {
    // Las peticiones fetch/XHR salen por la capa nativa: sin CORS y con la
    // cookie httpOnly del refresh guardada en el CookieManager privado de la
    // app, fuera del alcance de JavaScript.
    CapacitorHttp: { enabled: true },
    // Pantalla completa: el layout respeta las zonas seguras con
    // env(safe-area-inset-*) y las barras del sistema llevan iconos claros.
    SystemBars: {
      insetsHandling: "native",
      initialViewportFitValueHint: "cover",
      style: "DARK",
    },
    // El splash se oculta cuando la app ya está montada (src/lib/native.ts).
    SplashScreen: {
      launchAutoHide: false,
      backgroundColor: "#050505",
    },
  },
};

export default config;

import { App } from "@capacitor/app";
import { SystemBars, SystemBarsStyle } from "@capacitor/core";
import { SplashScreen } from "@capacitor/splash-screen";

import { completeGoogleLogin, isOAuthRedirect } from "@/lib/mobileOAuth";
import { isNative } from "@/lib/platform";

/**
 * Integración con el sistema operativo. Solo hace algo dentro de la app
 * nativa; en el navegador no registra nada.
 */
export async function initNativeShell(): Promise<void> {
  if (!isNative()) return;

  // Iconos claros en las barras del sistema: la app es oscura.
  await SystemBars.setStyle({ style: SystemBarsStyle.Dark }).catch(() => {});

  // Botón atrás de Android: navega por el historial de la SPA y, en la
  // primera pantalla, sale. `canGoBack` del WebView no ve las entradas que
  // añade pushState, así que se usa el índice que guarda React Router.
  await App.addListener("backButton", () => {
    const idx = (window.history.state as { idx?: number } | null)?.idx ?? 0;
    if (idx > 0) window.history.back();
    else void App.exitApp();
  });

  // Vuelta del login con Google (Custom Tabs → es.museo.app://oauth?code=…).
  await App.addListener("appUrlOpen", ({ url }) => {
    if (isOAuthRedirect(url)) void completeGoogleLogin(url);
  });

  await SplashScreen.hide().catch(() => {});
}

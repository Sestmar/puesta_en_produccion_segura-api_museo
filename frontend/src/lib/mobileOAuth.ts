import { Browser } from "@capacitor/browser";

import { apiRequest, setSessionHint } from "@/lib/api/client";
import type { TokenOut } from "@/lib/api/types";
import { GOOGLE_LOGIN_URL } from "@/lib/env";

/**
 * Login con Google en la app nativa.
 *
 * Google no permite iniciar sesión dentro de un WebView, así que el flujo se
 * abre en Custom Tabs. Al terminar, el backend redirige a
 * `es.museo.app://oauth?code=…` con un código de un solo uso, que solo sirve
 * junto al `verifier` (PKCE) que esta app generó al empezar: otra app que
 * intercepte el enlace no puede canjearlo.
 */

const VERIFIER_KEY = "museo:oauth-verifier";
const REDIRECT_PREFIX = "es.museo.app://oauth";

function base64Url(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function challengeFor(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return base64Url(new Uint8Array(digest));
}

export async function startGoogleLogin(): Promise<void> {
  const verifier = base64Url(crypto.getRandomValues(new Uint8Array(48)));
  sessionStorage.setItem(VERIFIER_KEY, verifier);
  const challenge = await challengeFor(verifier);
  const url = new URL(GOOGLE_LOGIN_URL);
  url.searchParams.set("client", "mobile");
  url.searchParams.set("challenge", challenge);
  await Browser.open({ url: url.toString() });
}

/** ¿Es el enlace de vuelta del login con Google? */
export function isOAuthRedirect(url: string): boolean {
  return url.startsWith(`${REDIRECT_PREFIX}?`) || url === REDIRECT_PREFIX;
}

/**
 * Canjea el código del enlace por una sesión. La cookie httpOnly del refresh
 * queda en el almacén nativo (CapacitorHttp) y la pantalla de login la usa
 * igual que en el flujo web (`?oauth=success`).
 */
export async function completeGoogleLogin(url: string): Promise<void> {
  await Browser.close().catch(() => {});
  const verifier = sessionStorage.getItem(VERIFIER_KEY);
  sessionStorage.removeItem(VERIFIER_KEY);
  const code = new URL(url.replace(REDIRECT_PREFIX, "https://app.invalid/oauth"))
    .searchParams.get("code");

  let outcome = "error";
  if (code && verifier) {
    try {
      await apiRequest<TokenOut>("/auth/google/mobile/exchange", {
        method: "POST",
        body: { code, verifier },
        auth: false,
        allowRefresh: false,
      });
      setSessionHint(true);
      outcome = "success";
    } catch {
      outcome = "error";
    }
  }
  window.location.replace(`/login?oauth=${outcome}`);
}

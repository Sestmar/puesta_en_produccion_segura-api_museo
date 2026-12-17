import { Capacitor } from "@capacitor/core";

/**
 * Único punto que decide si el código corre dentro de la app nativa
 * (Capacitor) o en el navegador. Todo comportamiento específico del móvil
 * debe pasar por aquí para que la web no cambie.
 */
export function isNative(): boolean {
  return Capacitor.isNativePlatform();
}

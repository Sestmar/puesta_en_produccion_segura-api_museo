/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** URL base del backend FastAPI (p. ej. http://127.0.0.1:8000). */
  readonly VITE_API_URL?: string;
  /** URL pública de la web (solo en el build móvil, para compartir enlaces). */
  readonly VITE_WEB_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

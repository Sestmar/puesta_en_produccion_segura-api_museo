# Versión móvil (Android con Capacitor)

Este documento describe cómo se ha construido la app Android del museo, qué decisiones de seguridad se tomaron y cómo se compila y se prueba.

> **Resumen.** La app es **híbrida**: el mismo frontend React se empaqueta con [Capacitor](https://capacitorjs.com) y habla con la API de producción, que no ha cambiado de contrato. El refresh token sigue en una cookie `httpOnly` gracias a `CapacitorHttp`. Google se abre en Custom Tabs con PKCE. El CI compila el APK en cada ejecución. La web, su imagen Docker y la suite Selenium no cambian.

---

**Descargar:** APK firmado y vídeo de demostración en la release [v1.0-movil](https://github.com/Sestmar/puesta_en_produccion_segura-api_museo/releases/tag/v1.0-movil). Instrucciones de instalación en la propia release.

## 1. Arquitectura

```text
┌───────────────────────── APK (es.museo.app) ─────────────────────────┐
│  WebView (https://localhost)                                         │
│    React + Vite (build --mode mobile)                                │
│    CSP en <meta> · viewport-fit=cover                                │
│        │ fetch()                                                     │
│        ▼                                                             │
│  CapacitorHttp (capa nativa) ── CookieManager privado (refresh)      │
│  Plugins: App · SplashScreen · Share · Browser · SystemBars (core)   │
│  Firebase Crashlytics (SDK nativo) ─────────────────────────────┐    │
└────────┬───────────────────────────────────────────────┬───────┼─────┘
         │ HTTPS                                         │       │ informes de fallos
         ▼                                               ▼       ▼
  API FastAPI (VPS, Dokploy)  ◀── callback ── accounts.google.com  Firebase
  https://museo-api.37.187.219.34.sslip.io                         (museo-oauth)
```

| Pieza | Dónde | Qué hace |
|---|---|---|
| Configuración de Capacitor | `frontend/capacitor.config.ts` | `appId`, `CapacitorHttp`, barras del sistema y splash |
| Build móvil | `frontend/vite.config.ts` (`--mode mobile`) | Fija la URL de la API, inyecta la CSP y `viewport-fit=cover` |
| Detección de plataforma | `frontend/src/lib/platform.ts` | `isNative()`: único punto que decide qué es específico del móvil |
| Integración con Android | `frontend/src/lib/native.ts` | Botón atrás, barras, splash y enlaces `es.museo.app://` |
| Login con Google | `frontend/src/lib/mobileOAuth.ts` + `app/routers/oauth.py` | Custom Tabs, PKCE y código de un solo uso |
| Proyecto nativo | `frontend/android/` | Proyecto Gradle versionado (sin keystore ni `google-services.json`) |
| Firebase | `frontend/android/app/build.gradle` | Crashlytics, solo si existe `google-services.json` |
| CI | job `android` en `.github/workflows/ci.yml` | APK de debug en cada ejecución; en `main`, release firmado y envío por App Distribution |

## 2. Decisiones de seguridad

### 2.1 Refresh token: cookie `httpOnly` sin cambiar el backend

El WebView carga la app desde `https://localhost` y la API vive en otro dominio. Con `SameSite=Lax`, el navegador no envía la cookie en un `fetch` entre sitios distintos. Se evaluaron dos opciones:

| Opción | Resultado |
|---|---|
| **A. `CapacitorHttp`** (elegida) | Las peticiones salen por la capa nativa y la cookie se guarda en el almacén privado de la app. JavaScript no la ve. No hay CORS. Rotación y detección de reutilización intactas |
| B. Refresh en el cuerpo + Keystore | Endpoints nuevos y el token pasaría por JavaScript (un XSS podría leerlo) |

La fase 0 lo validó en el emulador: login, dos refresh seguidos con tokens distintos (la cookie rotada sustituye a la vieja), persistencia tras cerrar la app a la fuerza y logout que invalida el access y el refresh. `CapacitorCookies` **no** se activa: no hace falta y expondría cookies a `document.cookie`.

### 2.2 CSP sin nginx

En el APK no hay cabeceras HTTP. El plugin de Vite inyecta la misma política que `frontend/security-headers.conf` como `<meta>`, con `connect-src` limitado a la API. La única diferencia es `frame-ancestors`, que no se admite en una `<meta>` (y un WebView no se puede incrustar). El `index.html` de la web no cambia.

### 2.3 Solo HTTPS

`cleartext` solo se activa con `CAP_LOCAL_API=1`, para el emulador contra la API local. Ese sync genera un `network_security_config.xml` que permite HTTP. El job `android` del CI falla si encuentra `cleartextTrafficPermitted="true"` o `usesCleartextTraffic="true"`, así que nunca puede llegar a un APK distribuible.

### 2.4 Sin copias de seguridad

`android:allowBackup="false"` y `data_extraction_rules.xml` excluyen todos los datos de la copia en la nube y de la transferencia entre dispositivos. El almacén de cookies contiene el refresh token y no debe salir del teléfono.

### 2.5 Login con Google: Custom Tabs + PKCE

Google bloquea el login dentro de un WebView (`disallowed_useragent`). El flujo móvil:

1. La app genera un `verifier` aleatorio (48 bytes) y abre `/auth/google/login?client=mobile&challenge=BASE64URL(SHA256(verifier))` en Custom Tabs.
2. El reto viaja firmado (HMAC) dentro del `state`. La cookie `oauth_state` sigue protegiendo contra el CSRF del login.
3. El callback no pone cookie. Redirige a `es.museo.app://oauth?code=…` con un código de un solo uso que caduca a los 60 s. En la base de datos solo se guarda su hash.
4. La app canjea `code + verifier` en `POST /auth/google/mobile/exchange` y recibe una sesión normal.

| Ataque | Defensa |
|---|---|
| Otra app registra `es.museo.app://` e intercepta el código | Sin el `verifier` no puede canjearlo, y su intento quema el código |
| Reenviar un código ya usado | Canje atómico (`UPDATE … WHERE used_at IS NULL`) |
| Probar varios `verifier` | Cualquier intento consume el código |
| Cambiar el reto dentro del `state` | La firma HMAC deja de coincidir (400) |
| Usuario desactivado tras el callback | El canje lo comprueba otra vez (400) |
| Open redirect | La URI de vuelta es fija en la configuración (`mobile_oauth_redirect_uri`) |

Se usa un esquema privado con nombre de dominio invertido (RFC 8252 §7.1) en lugar de un App Link verificado. Un App Link exige publicar la huella de la clave de firma de release, que aún no existe. Cuando exista, basta con cambiar `MOBILE_OAUTH_REDIRECT_URI`, servir `assetlinks.json` y añadir `autoVerify` al intent filter.

### 2.6 Secretos

| Secreto | Dónde vive |
|---|---|
| Keystore de firma (`ANDROID_KEYSTORE_BASE64`, contraseñas y alias) | Secretos de GitHub. El CI lo decodifica en `$RUNNER_TEMP` y lo borra tras firmar |
| `google-services.json` (`GOOGLE_SERVICES_JSON`) | Secreto de GitHub. El CI lo escribe antes de compilar; ignorado en `.gitignore` |
| Cuenta de servicio de App Distribution (`FIREBASE_APP_DISTRIBUTION_SA`) | Secreto de GitHub. Solo tiene el rol *Administrador de Firebase App Distribution*; el CI la borra tras subir el APK |

### 2.7 Firebase: Crashlytics y App Distribution

Firebase hace de plataforma de respaldo sin sustituir la API propia: los datos siguen en PostgreSQL y la autenticación en FastAPI. Está en el proyecto de Google Cloud `museo-oauth`, el mismo que aloja el cliente OAuth.

- **Crashlytics** recoge los fallos nativos de la app. Se integra solo con el SDK nativo de Android, sin plugin de JavaScript ni el SDK web de Firebase, así que el frontend web no cambia.
- **Activación condicional.** Gradle añade el SDK y sus plugins solo si existe `google-services.json`. Sin ese fichero el APK se compila sin Firebase y no puede fallar al arrancar por falta de configuración.
- **Datos mínimos.** Sin Google Analytics ni identificador de usuario: los informes llevan la traza, el modelo del dispositivo y un identificador de instalación anónimo.
- **Trazas legibles en release.** R8 ofusca el código; el plugin de Crashlytics sube el fichero de mapeo al compilar el release.
- **App Distribution.** En cada push a `main`, el CI envía el APK firmado al grupo de verificadores `profesor`.
- **Sin notificaciones push (FCM).** Un catálogo de museo no las necesita, y añadirlas exigiría una tabla, un endpoint y otro despliegue en producción.

## 3. Compilar

Requisitos: Android Studio (SDK y emulador), JDK 21 y **Node ≥ 24** (lo exige el CLI de Capacitor 9).

```bash
cd frontend
npm ci
npm run build:mobile            # API de producción
npm run cap:sync                # copia dist/ al proyecto Android
cd android && ./gradlew assembleDebug
```

Contra la API local desde el emulador (`10.0.2.2` es el host), con `REFRESH_COOKIE_SECURE=false` en el `.env` del backend:

```bash
VITE_API_URL=http://10.0.2.2:8001 npm run build:mobile
CAP_LOCAL_API=1 npm run cap:sync   # antes de hacer commit, vuelve a ejecutar cap:sync sin la variable
```

Para probar Google en local hay que usar `adb reverse tcp:8001 tcp:8001` y `VITE_API_URL=http://localhost:8001`, porque la `redirect_uri` de desarrollo es `localhost`.

Release firmado: el CI lo genera en cada push a `main` si existen los secretos. En local, exporta `MUSEO_KEYSTORE_PATH`, `MUSEO_KEYSTORE_PASSWORD`, `MUSEO_KEY_ALIAS` y `MUSEO_KEY_PASSWORD` y ejecuta `./gradlew assembleRelease`.

## 4. Pruebas manuales

Selenium no cubre el APK. Esta lista replica las suites funcionales (`tests_e2e/functional/test_01` a `test_06`) y añade casos propios del móvil. Emulador: Android 16, WebView Chromium 144. Móvil real: Xiaomi 23117RA68G con el APK release firmado (versión 122), instalado con `adb install`; los casos marcados se ven en el vídeo de demostración, y el 22 se comprobó con `run-as` (`package not debuggable`).

| # | Caso | Emulador | Móvil real |
|---|---|:---:|:---:|
| 1 | Catálogo público: obras, artistas y salas cargan desde producción | ✅ | ✅ |
| 2 | Login con usuario y contraseña desde el formulario | ✅ | ✅ |
| 3 | Refresh con rotación: dos refresh seguidos devuelven tokens distintos | ✅ | ☐ |
| 4 | La sesión sobrevive a cerrar la app a la fuerza | ✅ | ☐ |
| 5 | Logout: `/auth/me` y `/auth/refresh` devuelven 401 | ✅ | ☐ |
| 6 | El refresh no es accesible desde JavaScript | ✅ | ☐ |
| 7 | Mi colección: la página carga con sesión iniciada | ✅ | ✅ |
| 8 | Añadir y quitar una obra de Mi colección | ☐ | ☐ |
| 9 | Registro desde la pantalla de la app | ☐ | ☐ |
| 10 | Panel de administración con un usuario admin | ☐ | ☐ |
| 11 | Botón atrás: navega por el historial y, en la raíz, sale | ✅ | ☐ |
| 12 | Compartir una obra abre la hoja del sistema con el enlace web | ✅ | ☐ |
| 13 | CSP activa y sin violaciones en logcat | ✅ | ☐ |
| 14 | Zonas seguras: la cabecera no queda bajo la barra de estado | ✅ | ✅ |
| 15 | Ninguna página desborda en horizontal a 360 dp | ✅ | ✅ |
| 16 | El build de producción bloquea HTTP en claro | ✅ | ☐ |
| 17 | Google: el botón abre Custom Tabs sin `disallowed_useragent` | ✅ | ☐ |
| 18 | Google: cancelar vuelve a la app con un error | ✅ | ☐ |
| 19 | Google: el código entregado por el enlace inicia la sesión | ✅ | ☐ |
| 20 | Google: login completo con una cuenta real | ☐ | ☐ |
| 21 | App en segundo plano más de 30 min: el refresh renueva el access | ☐ | ☐ |
| 22 | El APK release (R8) arranca y no es depurable | ✅ | ✅ |
| 23 | Crashlytics: un fallo forzado (`adb shell am crash es.museo.app`) aparece en la consola | ☐ | ☐ |
| 24 | App Distribution: el verificador recibe el aviso e instala el APK | ☐ | ☐ |

## 5. Vídeo y capturas

**[Vídeo de demostración completo](demo-museo-movil.mp4)** (61 s, 17 MB, sin cortes): grabado en el móvil real con el APK release. Recorre el inicio, los artistas, las obras con sus filtros, la ficha de una obra, el login con un usuario cliente, Mi colección y las salas.

Capturas tomadas del mismo vídeo:

| Inicio | Obras | Ficha de obra | Sesión de cliente | Mi colección |
|---|---|---|---|---|
| ![Inicio](capturas/01-inicio.jpg) | ![Obras](capturas/02-obras.jpg) | ![Ficha de obra](capturas/03-ficha-obra.jpg) | ![Sesión de cliente](capturas/04-sesion-cliente.jpg) | ![Mi colección](capturas/05-mi-coleccion.jpg) |

## 6. Pendiente

- Completar en el móvil real los casos sin marcar (favoritos, registro, panel de administración, compartir, botón atrás, logout y Google).
- Comprobar en la consola de Firebase el fallo forzado y la primera distribución.

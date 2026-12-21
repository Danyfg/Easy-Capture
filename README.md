# Easy Capture

**Capturas de pantalla simples y páginas web completas en Windows.**

Easy Capture es una aplicación de escritorio para Windows que hace fácil capturar pantalla, región o ventana activa… y, cuando estás en el navegador, captura **la página completa** (todo el documento, no solo lo que se ve en la ventana), estés donde estés del scroll.

---

## Características

- **Página completa del navegador** (botón destacado o `Ctrl+Alt+F`):
  - **Modo captura** (recomendado): abre un navegador aparte con su propio perfil y un puerto de depuración local; la captura es instantánea, no mueve el teclado y no depende del scroll ni del tamaño de la ventana.
  - **Navegador normal** (Chrome, Edge, Brave, Vivaldi, Opera): si no está en modo captura, usa las herramientas de desarrollo del navegador (las DevTools que se abren con `F12`) para ejecutar «Capturar captura de pantalla de tamaño completo» sobre la pestaña activa. Por eso verás que las DevTools se abren y se cierran solas unos segundos; un aviso en pantalla lo explica mientras tanto. Conserva tu sesión (inicios de sesión, cookies…) y no necesita el modo captura. Todo el teclado enviado está protegido: si cambias de ventana, se cancela sin escribir nada.
  - **Firefox**: no permite la captura automática de página completa; Easy Capture lo explica y sugiere usar el modo captura.
- **Pantalla completa** (`Ctrl+Alt+P`): todos los monitores o solo el monitor donde está el cursor (configurable).
- **Región** (`Ctrl+Alt+R`): arrastra para elegir el área; `Esc` cancela.
- **Ventana activa** (`Ctrl+Alt+W`): la ventana que tengas en primer plano, sin sombras.
- **Retardo** de 0, 1, 3, 5 o 10 segundos.
- **Copiar al portapapeles** automáticamente, **sonido** de obturador y **aviso flotante** con acciones (Copiar · Abrir · Carpeta). El aviso no roba el foco.
- **Editor integrado**: rectángulo (`R`), círculo/elipse (`O`), flecha (`F`), lápiz (`L`), texto (`T`), bocadillo (`B`) y caja de texto (`C`); paleta de colores con color personalizado y grosor (fino, medio, grueso; también ajusta el tamaño del texto). `Mayús` dibuja cuadrados y círculos perfectos; `Esc` o un clic fuera terminan de escribir un texto. Además: deshacer, zoom/ajustar, copiar, guardar (con las anotaciones incrustadas), abrir carpeta y enviar a la papelera de reciclaje.
- **Bandeja del sistema**: se cierra a la bandeja y sigue lista para capturar. Clic en el icono muestra/oculta la ventana; el menú contextual permite capturar, abrir el modo captura, abrir la carpeta o salir.
- **Instancia única**: si vuelves a abrir Easy Capture, la instancia existente se muestra en lugar de duplicarse.
- **Ajustes** persistentes: carpeta de destino, portapapeles, sonido, monitores, retardo, atajos globales, navegador de captura, puerto de depuración, notificación, inicio con Windows.
- **Capturas recientes** en la ventana principal (abrir, editar, copiar, revelar en carpeta, eliminar).

---

## Uso rápido

1. Ejecuta `EasyCapture.exe` (o `dist\EasyCapture.exe` si lo compilas tú).
2. Desde la ventana principal, la bandeja del sistema o los atajos globales, captura lo que necesites.
3. En el aviso de la captura puedes **Copiar**, **Abrir** (editor) o **Carpeta**.

### Capturar una página web completa

**Opción A — Modo captura (recomendado):**

1. Pulsa **«Abrir modo captura»** en la ventana principal (o desde el menú de la bandeja).
2. Se abre un navegador Chromium aparte (Chrome, Edge, Brave, Vivaldi u Opera) con su propio perfil. Navega a la página que quieras (puedes iniciar sesión ahí si lo necesitas).
3. Deja esa ventana delante y pulsa **«Capturar página completa»** o `Ctrl+Alt+F`. La captura es instantánea (vía CDP) y guarda todo el alto de la página.
4. Cuando termines, pulsa **«Cerrar modo captura»**.

> El modo captura usa un perfil propio: no comparte cookies ni contraseñas con tu navegador habitual.

**Opción B — Tu navegador Chromium de siempre (sin modo captura):**

Con la pestaña que quieras ver delante, pulsa `Ctrl+Alt+F` o «Capturar página completa». Easy Capture abre las herramientas de desarrollo (DevTools, `F12`), ejecuta el comando de captura de tamaño completo, recoge el PNG descargado, lo borra de la carpeta de descargas y cierra las DevTools. Mientras tanto aparece un aviso: «Capturando página completa… Se abrirán las herramientas de desarrollo (F12) de tu navegador unos segundos». No cambies de ventana durante el proceso (unos segundos); si el foco cambia, la operación se cancela de forma segura.

Las páginas de más de 16000 px de alto se limitan a esa altura (se avisa en el resultado).

---

## Atajos por defecto

| Acción | Atajo |
| --- | --- |
| Capturar página completa del navegador | `Ctrl+Alt+F` |
| Capturar pantalla completa | `Ctrl+Alt+P` |
| Capturar región | `Ctrl+Alt+R` |
| Capturar ventana activa | `Ctrl+Alt+W` |

Todos son configurables en **Ajustes → Atajos de teclado globales** (deben incluir Ctrl, Alt o Win). Si otra aplicación ya usa una combinación, Easy Capture lo avisa.

En el editor: `Ctrl+Z` deshacer, `Ctrl+S` guardar, `Ctrl+C` copiar, `Esc` cancelar el trazo en curso / cerrar.

---

## Línea de comandos

```
EasyCapture.exe [opciones]

  --minimized            Inicia minimizado en la bandeja del sistema
  --capture <tipo>       Captura al arrancar: page | region | fullscreen | window
  --selftest             Comprueba el funcionamiento interno y sale (diagnóstico)
  --version              Muestra la versión
  --help                 Muestra la ayuda
```

Ejemplos: `EasyCapture.exe --minimized`, `EasyCapture.exe --capture page`, `EasyCapture.exe --selftest`.

`--selftest` (o `--diagnostico`) revisa recursos, carpetas, captura GDI, portapapeles, UI Automation, dependencias y navegadores detectados, sin abrir la ventana principal. Es útil para comprobar una instalación o el ejecutable compilado.

---

## Dónde se guarda todo

| Qué | Ubicación |
| --- | --- |
| Capturas | `%USERPROFILE%\Pictures\Easy Capture` (se cambia en Ajustes → Carpeta de destino) |
| Ajustes | `%APPDATA%\EasyCapture\config.json` |
| Historial de capturas recientes | `%APPDATA%\EasyCapture\history.json` |
| Estado en tiempo de ejecución (navegador de captura) | `%APPDATA%\EasyCapture\runtime.json` |
| Perfil del navegador en modo captura | `%LOCALAPPDATA%\EasyCapture\capture-profile-<navegador>` |
| Registro de errores inesperados | `%LOCALAPPDATA%\EasyCapture\error.log` |

**Privacidad:** todo ocurre en tu equipo. La única comunicación de red es local (`127.0.0.1`) entre Easy Capture y el navegador en modo captura.

---

## Ejecutar desde el código

Requisitos: Windows 10/11 de 64 bits y Python 3.10+ de 64 bits.

```powershell
python -m pip install -r requirements.txt
python run_easy_capture.py
```

Opcionalmente, para generar de nuevo el icono y el sonido:

```powershell
python tools\make_assets.py
```

---

## Compilar el ejecutable

```powershell
python -m pip install -r requirements-dev.txt
.\build.ps1
```

El resultado es **`dist\EasyCapture.exe`**: un único archivo (≈ 40 MB), sin ventana de consola, con icono y metadatos de versión. `build.ps1` llama a PyInstaller con `easy_capture.spec` (`--noconfirm --clean`); también puedes ejecutar directamente:

```powershell
python -m PyInstaller --noconfirm --clean easy_capture.spec
```

El ejecutable no está firmado digitalmente, así que SmartScreen o tu antivirus pueden pedir confirmación la primera vez que lo ejecutes.

---

## Estructura del proyecto

```
Easy-Capture/
├─ run_easy_capture.py        Punto de entrada (también el usado por PyInstaller)
├─ easy_capture.spec          Especificación de PyInstaller (ejecutable único)
├─ build.ps1                  Script de compilación
├─ requirements.txt           Dependencias de ejecución
├─ requirements-dev.txt       Dependencias para compilar (PyInstaller)
├─ assets/                    icon.ico, icon.png, shutter.wav
├─ tools/
│  ├─ make_assets.py          Genera el icono y el sonido
│  └─ version_info.txt        Metadatos de versión del .exe
└─ src/easy_capture/
   ├─ app.py                  Controlador: ventana, bandeja, atajos, IPC, capturas
   ├─ capture_service.py      Orquestación: obtener imagen, guardar, portapapeles, historial
   ├─ screen_capture.py       Captura GDI (BitBlt) del escritorio y recorte por ventana/región
   ├─ browser.py              Detección de navegadores, lectura de URL (UIA), modo captura
   ├─ cdp.py                  Captura de página completa por Chrome DevTools Protocol
   ├─ devtools_fallback.py    Captura vía DevTools integradas (navegador normal)
   ├─ input_sim.py            SendInput con protección de foco
   ├─ hotkeys.py              Atajos globales (RegisterHotKey)
   ├─ selftest.py             Autodiagnóstico (--selftest)
   ├─ winapi.py               Utilidades Win32 (DPI, ventanas, portapapeles, inicio)
   ├─ paths.py, config.py     Rutas, ajustes, historial y estado
   ├─ sound.py                Sonido de obturador
   └─ ui/                     Tema oscuro, iconos vectoriales, ventana, avisos, editor,
                              superposición de región, diálogo de ajustes
```

---

## Limitaciones y notas

- Solo Windows 10/11 de 64 bits (usa Win32: `BitBlt`, `SendInput`, `RegisterHotKey`, UI Automation).
- **Firefox** no permite la captura automática de página completa mediante DevTools; usa el modo captura (Chromium) para páginas en Firefox.
- La captura en un navegador normal depende del menú de comandos de DevTools y de su idioma (se prueban varios: español, inglés, portugués, francés, alemán, italiano, ruso y polaco). Si tu navegador no responde a tiempo, usa el modo captura.
- El modo captura requiere tener instalado Chrome, Edge, Brave, Vivaldi u Opera.
- La captura de pantalla usa GDI sobre el escritorio virtual; en equipos con escalado DPI mixto se trabaja siempre en píxeles físicos.

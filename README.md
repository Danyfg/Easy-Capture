# Easy Capture

**Capturas de pantalla simples y páginas web completas en Windows.**

Easy Capture es una aplicación de escritorio para Windows que hace fácil capturar pantalla, región o ventana activa… y, cuando estás en el navegador, captura **la página completa** (todo el documento, no solo lo que se ve en la ventana), estés donde estés del scroll.

---

## Características

- **Pantalla con scroll** (`Ctrl+Alt+F`). Detecta el navegador en primer plano y une las capturas automáticamente. Funciona con Chrome, Edge, Brave, Opera y Vivaldi. En Firefox busca el documento visible mediante la accesibilidad de Windows.
- **Pantalla completa** (`Ctrl+Alt+P`): todos los monitores o solo el monitor donde está el cursor (configurable).
- **Región** (`Ctrl+Alt+R`): arrastra para elegir el área; `Esc` cancela.
- **Forma libre** (`Ctrl+Alt+L`): dibuja a mano el contorno de lo que quieras capturar; lo de fuera queda transparente. También se llega desde **Región**, con los botones de arriba o la barra espaciadora.
- **Grabar vídeo** (`Ctrl+Alt+V` para empezar y para detener): pantalla completa o una región, en MP4. El sonido del equipo y el micrófono se activan por separado; con los dos apagados se graba sin audio. Incluye pausa, y los controles no salen en el vídeo.
- **Copiar el texto de una captura** (OCR): botón **Copiar texto** del editor o clic derecho en una captura reciente. Usa el lector de Windows, sin internet.
- **Ocultar datos sensibles**: el botón **Ocultar datos** del editor busca correos, teléfonos, tarjetas, cuentas, documentos de identidad, contraseñas, nombres, direcciones y fechas de nacimiento, y los tapa. Unos se reconocen por su formato y otros por la etiqueta que llevan al lado o encima («Nombre», «Contraseña»…). En **Ajustes** se elige qué tipos se ocultan, palabras propias, si se tapan o se pixelan, y si se hace también automáticamente al capturar (desactivado de serie). La detección puede fallar: revisa siempre la imagen.
- **Exportar e imprimir**: clic derecho en una captura reciente (o los botones del editor) para guardarla en PDF, JPG, WebP o PNG, o imprimirla. Las capturas largas se reparten en páginas A4. Los vídeos se exportan a MP4 o a GIF animado (12,5 imágenes/s, 960 px de ancho como máximo, sin sonido).
- **Ventana activa** (`Ctrl+Alt+W`): la ventana que tengas en primer plano, sin sombras.
- **Retardo** de 0, 1, 3, 5 o 10 segundos.
- **Copiar al portapapeles** automáticamente, **sonido** de obturador y **aviso flotante** con acciones (Copiar · Abrir · Carpeta). El aviso no roba el foco.
- **Editor integrado**: seleccionar (`V`: mover, cambiar tamaño, color y grosor, corregir textos con doble clic, eliminar con `Supr`), pixelar (`P`), tapar con color sólido (`S`), rehacer (`Ctrl+Y`), recortar (`X`: arrastra la zona, ajusta los bordes y confirma con `Intro`), rectángulo (`R`), círculo/elipse (`O`), flecha (`F`), lápiz (`L`), marcador fluorescente (`M`; `Mayús` lo hace recto), borrador de anotaciones (`E`), numeración (`N`: cada clic pone el círculo siguiente, 1, 2, 3…; al quitar uno, los demás se renumeran; doble clic con Seleccionar cambia el número), texto (`T`), bocadillo (`B`) y caja de texto (`C`); paleta de colores con color personalizado y grosor (fino, medio, grueso; también ajusta el tamaño del texto). `Mayús` dibuja cuadrados y círculos perfectos; `Esc` o un clic fuera terminan de escribir un texto. Además: exportar (PDF, JPG, WebP o PNG), imprimir (`Ctrl+P`), deshacer, zoom/ajustar, copiar, guardar (con las anotaciones incrustadas), abrir carpeta y enviar a la papelera de reciclaje.
- **Bandeja del sistema**: se cierra a la bandeja y sigue lista para capturar. Clic en el icono muestra/oculta la ventana; el menú contextual permite capturar, abrir el modo captura, abrir la carpeta o salir.
- **Instancia única**: si vuelves a abrir Easy Capture, la instancia existente se muestra en lugar de duplicarse.
- **Ajustes** persistentes: carpeta de destino, portapapeles, sonido, monitores, retardo, atajos globales, notificación, inicio con Windows.
- **Capturas recientes** en la ventana principal (abrir, editar, copiar, revelar en carpeta, eliminar).

---

## Uso rápido

1. Ejecuta `EasyCapture.exe` (o `dist\EasyCapture.exe` si lo compilas tú).
2. Desde la ventana principal, la bandeja del sistema o los atajos globales, captura lo que necesites.
3. En el aviso de la captura puedes **Copiar**, **Abrir** (editor) o **Carpeta**.

### Capturar una página web completa

1. Deja la página delante, con toda la ventana visible. Es preferible maximizarla.
2. Pulsa **Pantalla con scroll**, a la derecha de **Ventana activa**. Tienes al menos 3 segundos para dejar la web en primer plano. Si prefieres usar el teclado desde tu navegador habitual, pulsa y suelta `Ctrl+Alt+F`.
3. Espera sin mover el ratón ni cambiar de ventana. Easy Capture mueve el puntero al centro, sube al inicio, baja por la página y une los fragmentos. Al terminar intenta recuperar la posición anterior. Si cambias de ventana o mueves el ratón, la captura se cancela y la página puede quedar desplazada.

Las páginas de más de 16000 px de alto se limitan a esa altura (se avisa en el resultado).

---

## Atajos por defecto

| Acción | Atajo |
| --- | --- |
| Pantalla con scroll | `Ctrl+Alt+F` |
| Capturar pantalla completa | `Ctrl+Alt+P` |
| Capturar región | `Ctrl+Alt+R` |
| Capturar ventana activa | `Ctrl+Alt+W` |
| Capturar forma libre | `Ctrl+Alt+L` |
| Grabar vídeo / detener | `Ctrl+Alt+V` |

Todos son configurables en **Ajustes → Atajos de teclado globales** (deben incluir Ctrl, Alt o Win). Si otra aplicación ya usa una combinación, Easy Capture lo avisa.

En el editor: `Ctrl+Z` deshacer, `Ctrl+S` guardar, `Ctrl+C` copiar, `Esc` cancelar el trazo en curso / cerrar.

---

## Línea de comandos

```
EasyCapture.exe [opciones]

  --minimized            Inicia minimizado en la bandeja del sistema
  --capture <tipo>       Captura al arrancar: page | region | freeform | fullscreen | window | video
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
   ├─ scroll_stitch.py        Desplazamiento y unión de capturas del navegador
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
- En Firefox y otros navegadores la detección depende de que Windows pueda identificar el documento visible. Si no se encuentra la página, la captura se cancela.
- Los elementos fijos, animaciones, zonas uniformes y paneles con desplazamiento propio pueden producir cortes o repeticiones. Se recorta una franja a la derecha para excluir la barra de desplazamiento. Si el resultado queda incompleto, maximiza el navegador y espera a que la página termine de cargar.
- El modo captura opcional sigue disponible en el menú de la bandeja. Abre un navegador Chromium aparte y permite capturar con el atajo sin desplazar la página.
- La captura de pantalla usa GDI sobre el escritorio virtual; en equipos con escalado DPI mixto se trabaja siempre en píxeles físicos.

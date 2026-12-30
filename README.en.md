<div align="center">

[Español](README.md) · **English**

<img src="assets/icon.png" width="112" alt="">

# Easy Capture

**Capture, explain and share what's on your screen.**<br>
Regions, windows, whole web pages and video, with a full editor. For Windows, no accounts, no internet. In Spanish and English.

[What it does](#what-it-does) · [Tutorials](#learn-inside-the-app) · [Shortcuts](#shortcuts) · [All features](#all-features) · [License](#license)

### [⬇ Download for Windows](https://github.com/Danyfg/Easy-Capture/releases/latest/download/EasyCapture.exe)

A single 78 MB file · 64-bit Windows 10 and 11 · [How to install it](#install)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/imagenes/en/principal-oscuro.png">
  <img src="docs/imagenes/en/principal-claro.png" alt="Main window: the ways to capture on the left and recent captures on the right">
</picture>

</div>

## What it does

### Capture exactly what you want

Drag a rectangle or click the highlighted window. Measuring tapes show its size, and you can adjust the edges before saving. There's also freeform, full screen, active window and a delay.

<img src="docs/imagenes/en/region.png" alt="Selecting a region, with measuring tapes and the Copy, Save, Edit and Cancel buttons">

### Whole pages, top to bottom

Bring a web page, a PDF or a Word document to the front and press <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>F</kbd>. Easy Capture scrolls down by itself and joins the pieces into a single image.

<img src="docs/imagenes/en/scroll.png" alt="On the left, a web page in the browser; on the right, the same page captured in full">

### Explain with arrows, numbers and text

The editor has arrows, frames, numbering, a spotlight, speech bubbles, cropping and much more. Anything you add can still be changed another day, even after saving.

<img src="docs/imagenes/en/editor.png" alt="Editor with a capture marked up with a frame, an arrow, some text and two numbers">

### Hide personal data in one click

It finds email addresses, phone numbers, cards, passwords, names and addresses, and covers them. Everything is analyzed on your computer. It can do this on every capture, before saving it: turn on **Hide data** in the main window. Detection can miss things, so always check the image.

<img src="docs/imagenes/en/ocultar.png" alt="Editor with the personal data on a form covered in black">

### Record your screen and trim the rest

Record in MP4 with your computer's sound and your microphone. Then, in the video editor, split, trim, reorder, speed up and mute clips, and blur anything that shouldn't be seen. The original isn't touched: a copy is saved.

<img src="docs/imagenes/en/video.png" alt="Video editor with four clips on the timeline and a blurred area over the data on a form">

### And there's more

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/imagenes/en/aviso.png" alt="Notification in the corner with the Copy, Edit, Pin and Open folder buttons"><br>
<b>Ready right away.</b> It's already copied, and the notification lets you edit it or pin it on top of other windows.
</td>
<td width="50%" valign="top">
<img src="docs/imagenes/en/color.png" alt="Color picker magnifier showing the HEX and RGB color"><br>
<b>Color picker.</b> Copy the color of any point on the screen, in HEX or RGB.
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/imagenes/en/unir.png" alt="Three captures chosen to be joined, numbered"><br>
<b>Join captures.</b> Pick them in order and put them together in a column or a row.
</td>
<td valign="top">
<img src="docs/imagenes/en/fondo.png" alt="Capture of some code with a gradient background, rounded corners and a shadow"><br>
<b>Backgrounds.</b> Color, gradient, margin, corners and shadow for your presentations.
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/imagenes/en/texto.png" alt="Window with the text read from a capture"><br>
<b>Copy the text</b> in an image, using the Windows text reader.
</td>
<td valign="top">
<img src="docs/imagenes/en/qr.png" alt="Window with the contents of a QR code and the site it leads to"><br>
<b>Read QR codes</b> and see where they lead before opening them.
</td>
</tr>
</table>

It also turns videos into GIFs, and **exports or prints** captures as PDF, JPG, WebP or PNG.

## Learn inside the app

The **Tutorials** button, at the bottom of the main window (or <kbd>F1</kbd>), explains every feature step by step. A miniature desktop shows what each step does, and many lessons have a button to try it on the spot, including a made-up image to practice with the editor.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/imagenes/en/tutoriales-oscuro.png">
  <img src="docs/imagenes/en/tutoriales-claro.png" alt="Editor tutorial, with numbered steps and the list of topics">
</picture>

## Shortcuts

They work from any program and can be changed in **Settings → Shortcuts** (they must include Ctrl, Alt or Win). If another app already uses a combination, Easy Capture tells you.

| Action | Shortcut |
| --- | --- |
| Capture a region | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>R</kbd> |
| Capture a freeform shape | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>L</kbd> |
| Capture the full screen | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>P</kbd> |
| Capture the active window | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>W</kbd> |
| Scrolling capture | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>F</kbd> |
| Record video / stop | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>V</kbd> |
| Color picker | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>C</kbd> |

The editor's shortcuts are in **Tutorials → Shortcuts**.

## Install

You need 64-bit Windows 10 or 11 and nothing else: Easy Capture is a single file with no installer.

1. Download [`EasyCapture.exe`](https://github.com/Danyfg/Easy-Capture/releases/latest/download/EasyCapture.exe) and open it. When you close the window it stays in the system tray, next to the clock.
2. Press <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>R</kbd> and drag over whatever you want to capture.
3. Paste it with <kbd>Ctrl</kbd> + <kbd>V</kbd>, or open it in the editor from the notification.

> **"Windows protected your PC".** This may appear the first time, because the program isn't digitally signed. Click **More info → Run anyway**.

> **Copying text and Hide data** use the Windows text reader, which usually comes with your system language. If it's missing, Easy Capture explains how to add it.

You can also [build it](#building-the-executable) or [run it from source](#running-from-source).

> **Privacy.** Everything happens on your computer. The only network communication is local (`127.0.0.1`), between Easy Capture and the browser in capture mode.

## All features

<details>
<summary><b>Ways to capture</b></summary>

- **Region** (`Ctrl+Alt+R`): drag to choose the area, or click the window or panel highlighted under the mouse (the wheel goes from the panel to its window and to the whole screen). A magnifier helps you be precise. Before accepting, you can move or resize it with the mouse or the arrow keys (`Shift`: resize; `Ctrl`: 10 at a time) and choose **Copy** (`Ctrl+C`, without saving a file), **Save** (`Enter`) or **Edit** (`Ctrl+E`). `R` brings back the previous area and `Esc` cancels. The magnifier and this step can be turned off in Settings.
- **Freeform** (`Ctrl+Alt+L`): draw the outline of what you want to capture by hand; everything outside becomes transparent. You can also get to it from **Region**, with the buttons at the top or the space bar.
- **Full screen** (`Ctrl+Alt+P`): all monitors or only the one the pointer is on (configurable).
- **Active window** (`Ctrl+Alt+W`): the window you have in the foreground, without shadows.
- **Scrolling capture** (`Ctrl+Alt+F`): whole web pages, and also documents in other apps (PDF, Word, text editors…). It detects the browser in the foreground and joins the captures automatically. Works with Chrome, Edge, Brave, Opera and Vivaldi. In Firefox it looks for the visible document through Windows accessibility.
- **Delay** of 0, 1, 3, 5 or 10 seconds.
- **Mouse pointer**: choose in **Settings** whether it appears in captures (off by default). This doesn't apply to scrolling captures, where it never appears, or to videos, where it always does.
- **HDR displays**: captures come out with normal colors, not blown out. This doesn't apply to scrolling captures, videos or rotated monitors.
- **Color picker** (`Ctrl+Alt+C`, or the button in the main window): a magnifier shows the HEX and RGB color of any pixel on the screen. One click copies the HEX value; the notification also lets you copy the RGB value. The arrow keys move one pixel (ten with `Shift`).

#### Capturing a whole web page

1. Bring the page to the front, with the entire window visible. Maximizing it works best.
2. Click **Scrolling capture**. You have at least 3 seconds to bring the page to the foreground. If you'd rather use the keyboard from your usual browser, press and release `Ctrl+Alt+F`.
3. Wait without moving the mouse or switching windows. Easy Capture moves the pointer to the center, goes to the top, scrolls down the page and joins the pieces. When it finishes, it tries to go back to the previous position. If you switch windows or move the mouse, the capture is canceled and the page may stay scrolled.

#### Capturing a whole document (PDF, Word and other apps)

It works the same way: bring the document to the front and click **Scrolling capture** or press `Ctrl+Alt+F`. Easy Capture turns the wheel slightly to find out which part of the window scrolls and captures only that part, without menus or bars. If the window has several panels, leave the mouse over the one you want. The limit is 30,000 px in height (about 25 pages at 100%); for longer documents you only get the beginning. If there's nothing to scroll, the window is captured.

Web pages taller than 16,000 px are limited to that height (the result tells you).

</details>

<details>
<summary><b>Video</b></summary>

- **Record video** (`Ctrl+Alt+V` to start and to stop): full screen or a region, in MP4. The computer's sound and the microphone are turned on separately; with both off, there's no audio. You can pause, and the controls don't appear in the video.
- **Edit video**: click a video in **Recent captures**. Split it at the playhead (`S`), trim it by dragging a clip's edges, reorder it by dragging (`Alt+←` / `Alt+→`), mute one clip or all of them (`M`) and remove what you don't need (`Del`). Each clip can run from ×0.5 to ×4 without changing the pitch.
- **Change only a part**: click **Select** (`P`) and drag over the timeline, or drag while holding `Shift`. Whatever you click next (mute, speed, blur, remove) applies only to that part.
- **Hide part of the video**: click **Blur** (`D`) and drag over the image; you can also pixelate or cover. The area lasts as long as the clip or the selected part, and you adjust it with its bar, below the timeline. It's fixed: it doesn't follow things that move. For passwords, **Cover** is the better choice.
- **Save a frame** (`C`): the image you see becomes another capture and opens in the image editor.
- **When you're done**: `Space` plays and `Ctrl+Z` undoes. **Save copy** creates a new video; the original doesn't change. You can also export to MP4 or GIF.

</details>

<details>
<summary><b>Editor</b></summary>

- **Marking tools**: rectangle (`R`), circle/ellipse (`O`), arrow (`F`), straight line (`I`), pencil (`L`), highlighter (`M`; `Shift` keeps it straight), spotlight (`K`: highlights an area and dims the rest) and numbering (`N`: each click adds the next circle, 1, 2, 3…; if you remove one, the others are renumbered; double-click with Select to change the number). `Shift` draws perfect squares and circles, and straight or diagonal lines and arrows.
- **Text**: text (`T`), speech bubble (`B`) and text box (`C`). `Esc` or a click outside finishes the text.
- **Hiding**: pixelate (`P`), blur (`D`) and cover with a solid color (`S`); all three can hide what's inside or outside the area. A shape's fill is no good for hiding data, because what's underneath is kept so the shape can be removed: use Pixelate or Cover, and always Cover for passwords.
- **Selecting and correcting**: Select (`V`) moves, resizes, changes color and thickness, corrects text with a double click, deletes with `Del`, duplicates with `Ctrl+D` and changes the order with `Ctrl+PgUp`/`Ctrl+PgDn` or a right click. There's also an annotation eraser (`E`), undo and redo (`Ctrl+Y`).
- **Colors and thickness**: a palette with custom colors, fill for rectangles and circles, and thin, medium or thick strokes (which also set the text size).
- **Crop** (`X`): drag the area, adjust the edges and confirm with `Enter`; free proportions, 1:1, 4:3, 3:2, 16:9 or 9:16.
- **Finishing**: copy, save (annotations become part of the PNG, although Easy Capture can still change them), export (PDF, JPG, WebP or PNG), print (`Ctrl+P`), zoom/fit, open the folder and send to the Recycle Bin.
- **Open any image**: **Open image** in the main window or the tray, or drag the file onto the window. There's also **Edit the copied image**, in the tray. You work on a copy in the captures folder: the original doesn't change.
- **Rotate, flip and add images on top**: the editor's **Image** button. `Ctrl+R` rotates right (`Ctrl+Shift+R`, left), `Ctrl+H` flips and `Ctrl+V` pastes the copied image; you can also drag a file in. Annotations follow the image and text stays upright.
- **Background and shadow**: the editor's **Background** button adds a plain, gradient or transparent background, a margin, a shadow and rounded corners.
- **Keep editing after saving**: when you reopen an edited capture, its annotations and background can be changed or removed. Anything pixelated, blurred, covered or cropped is final once you close the editor: what was underneath isn't kept.

</details>

<details>
<summary><b>Personal data, text and QR codes</b></summary>

- **Hide sensitive data**: the editor's **Hide data** button finds email addresses, phone numbers, cards, accounts, identity documents, passwords, names, addresses and dates of birth, and covers them. Some are recognized by their format and others by the label next to or above them ("Name", "Password"…). In **Settings** you choose which types are hidden, your own words, whether they're covered or pixelated, and whether it also happens automatically when capturing (off by default; turn it on with the **Hide data** switch, at the bottom of the main window). Detection can miss things: always check the image.
- **Copy the text in a capture** (OCR): the editor's **Copy text** button, or right-click a recent capture. It uses the Windows text reader, without internet.
- **Read QR codes**: the QR code button in the editor, or right-click a recent capture. It shows the contents and which site they lead to, and lets you copy them or open the link. It never opens it by itself.

<img src="docs/imagenes/en/ajustes.png" alt="Sensitive data settings: which types are covered and how">

</details>

<details>
<summary><b>After capturing</b></summary>

- **Copies to the clipboard** automatically, with a shutter **sound** and a **floating notification** with actions (Copy · Edit · Pin · Open folder). The notification doesn't steal the focus.
- **Recent captures** in the main window (open, edit, copy, show in folder, delete).
- **Pin to the screen**: the notification's **Pin** button, the pin in the editor or a right click leave the capture floating on top of other windows. Drag it to move it; the wheel changes its size and `Ctrl`+wheel its transparency; `Esc` removes it. Pinned captures hide by themselves when you capture a window or a scrolling page.
- **Join captures**: **Join captures** in the main window, or right-click a recent capture → **Join with others…**. Click them in the order you want and choose below whether they go in a column or a row, together or spaced. The three dots hold the background color, matching sizes and adding other image files.
- **Export and print**: right-click a recent capture (or use the editor's buttons) to save it as PDF, JPG, WebP or PNG, or print it. Long captures are split into A4 pages. Videos are exported to MP4 or animated GIF (12.5 frames/s, up to 960 px wide, no sound).

</details>

<details>
<summary><b>The app</b></summary>

- **Tutorials**: at the bottom of the main window, in the tray or with `F1`.
- **Light and dark theme**: in **Settings → Startup and appearance**, choose **Same as Windows** (default), **Light** or **Dark**. The sun or moon button, at the bottom of the main window, switches between them.
- **Language**: **Español** or **English**, in **Settings → Startup and appearance**. It changes right away, tutorials included. Until you choose one, it follows Windows (English if it isn't Spanish).
- Persistent **settings**: destination folder, clipboard, sound, monitors, pointer, magnifier, delay, global shortcuts, notification, start with Windows.
- **System tray**: it closes to the tray and stays ready to capture. Clicking the icon shows or hides the window; its menu lets you capture, open capture mode, open the folder or quit.
- **Single instance**: if you open Easy Capture again, the existing window is shown instead of a second one.

</details>

---

## Command line

```
EasyCapture.exe [options]

  --minimized            Start minimized in the system tray
  --capture <type>       Capture on startup: page | region | freeform | fullscreen | window | video | color
  --selftest             Check that everything works internally and exit (diagnostics)
  --version              Show the version
  --help                 Show the help
```

Examples: `EasyCapture.exe --minimized`, `EasyCapture.exe --capture page`, `EasyCapture.exe --selftest`.

`--selftest` checks resources, folders, GDI capture, the clipboard, UI Automation, dependencies and detected browsers, without opening the main window. It's useful for checking an installation or a freshly built executable.

---

## Where everything is stored

| What | Location |
| --- | --- |
| Captures | `%USERPROFILE%\Pictures\Easy Capture` (change it in Settings → Capture) |
| Settings | `%APPDATA%\EasyCapture\config.json` |
| Recent captures history | `%APPDATA%\EasyCapture\history.json` |
| Runtime state (capture browser) | `%APPDATA%\EasyCapture\runtime.json` |
| Browser profile in capture mode | `%LOCALAPPDATA%\EasyCapture\capture-profile-<browser>` |
| Unannotated image of edited captures (deleted along with the capture) | `%LOCALAPPDATA%\EasyCapture\edits` |
| Unexpected error log | `%LOCALAPPDATA%\EasyCapture\error.log` |

---

## Running from source

Requirements: 64-bit Windows 10/11 and 64-bit Python 3.10+.

```powershell
python -m pip install -r requirements.txt
python run_easy_capture.py
```

Optionally, to regenerate the icon, the sound and the practice image:

```powershell
python tools\make_assets.py
```

---

## Building the executable

```powershell
python -m pip install -r requirements-dev.txt
.\build.ps1
```

The result is **`dist\EasyCapture.exe`**: a single file (≈ 78 MB), with no console window, and with an icon and version metadata. `build.ps1` calls PyInstaller with `easy_capture.spec` (`--noconfirm --clean`); you can also run it directly:

```powershell
python -m PyInstaller --noconfirm --clean easy_capture.spec
```

The executable isn't digitally signed, so SmartScreen or your antivirus may ask for confirmation the first time you run it.

---

## Project structure

The code comments and the interface's source text are in Spanish; the English translation is in `english.py`.

```
Easy-Capture/
├─ run_easy_capture.py        Entry point (also used by PyInstaller)
├─ easy_capture.spec          PyInstaller spec (single executable)
├─ build.ps1                  Build script
├─ requirements.txt           Runtime dependencies
├─ requirements-dev.txt       Build dependencies (PyInstaller)
├─ assets/                    icon.ico, icon.png, shutter.wav, practica.png and practica_en.png (the tutorials' image)
├─ README.md, README.en.md    This page, in Spanish and English
├─ LICENSE, THIRD_PARTY.md    License and third-party components
├─ docs/imagenes/             Images on this page (en/: the ones for the English version)
├─ design/logo/               Icon proposals (E is the current one), the previous icon and how they're drawn
├─ tools/
│  ├─ make_assets.py          Generates the icon, the sound and the practice image
│  └─ version_info.txt        Version metadata for the .exe
└─ src/easy_capture/
   ├─ app.py                  Controller: window, tray, shortcuts, IPC, captures
   ├─ capture_service.py      Orchestration: get the image, save, clipboard, history
   ├─ screen_capture.py       GDI (BitBlt) desktop capture and cropping by window/region
   ├─ hdr.py                  Correct colors on HDR monitors
   ├─ browser.py              Browser detection, URL reading (UIA), capture mode
   ├─ cdp.py                  Whole-page capture over the Chrome DevTools Protocol
   ├─ scroll_stitch.py        Scrolling and joining captures
   ├─ scroll_area.py          Which part of a window scrolls (apps that aren't browsers)
   ├─ edits.py                Annotations that stay editable after saving
   ├─ framing.py              Background, margin, shadow and rounded corners
   ├─ joiner.py               Joining several captures into one
   ├─ input_sim.py            SendInput with focus protection
   ├─ hotkeys.py              Global shortcuts (RegisterHotKey)
   ├─ selftest.py             Self-diagnosis (--selftest)
   ├─ winapi.py               Win32 utilities (DPI, windows, clipboard, startup)
   ├─ paths.py, config.py     Paths, settings, history and state
   ├─ i18n.py, english.py     Language: Spanish is in the code and English in english.py
   ├─ sound.py                Shutter sound
   └─ ui/                     Light and dark themes, vector icons, window, settings, tutorials,
                              notifications, editor and region overlay
```

---

## Limitations and notes

- 64-bit Windows 10/11 only (it uses Win32: `BitBlt`, `SendInput`, `RegisterHotKey`, UI Automation).
- In Firefox and other browsers, detection depends on Windows being able to identify the visible document. If the page isn't found, the capture is canceled.
- Fixed elements, animations, uniform areas and panels with their own scrolling can cause cuts or repeats. A strip on the right is trimmed to leave out the scroll bar. If the result is incomplete, maximize the browser and wait for the page to finish loading.
- The optional capture mode is still available in the tray menu. It opens a separate Chromium browser and lets you capture with the shortcut without scrolling the page.
- Screen capture uses GDI over the virtual desktop; on computers with mixed DPI scaling, everything is done in physical pixels.

---

## Contributing

Bugs and ideas go in [Issues](https://github.com/Danyfg/Easy-Capture/issues), in Spanish or English. If you want to change the code, start with [CONTRIBUTING.md](CONTRIBUTING.md#contributing). For a privacy or security bug, follow [SECURITY.md](SECURITY.md#security). This project has a [code of conduct](CODE_OF_CONDUCT.md).

## License

Copyright © 2026 Danyfg

Easy Capture is free software: you can use, study, modify and share it under the [GNU General Public License](LICENSE), version 3 or later. If you distribute a modified version, you must do so under the same license and offer its source code. It comes without any warranty.

It includes third-party components under their own licenses: [THIRD_PARTY.md](THIRD_PARTY.md).

# Cómo contribuir

**Español** · [English](#contributing)

Gracias por querer mejorar Easy Capture. Al participar aceptas el [código de conducta](CODE_OF_CONDUCT.md).

## Avisar de un fallo o proponer algo

Abre una [incidencia](https://github.com/Danyfg/Easy-Capture/issues), en español o en inglés. Si es un fallo, incluye:

- qué hiciste, qué esperabas y qué ocurrió;
- la versión de Windows, cuántos monitores tienes y su escala;
- el resultado de `EasyCapture.exe --selftest`.

Antes de enviar una captura o ese resultado, quita tus datos personales: el resultado incluye rutas con tu nombre de usuario. Los fallos de privacidad o seguridad van [por privado](SECURITY.md).

## Cambiar el código

Necesitas Windows 10 u 11 de 64 bits y Python 3.10 o posterior.

```powershell
python -m pip install -r requirements-dev.txt
python run_easy_capture.py
```

Si el cambio es grande, coméntalo antes en una incidencia. Después:

1. Crea una rama y haz un cambio por *pull request*.
2. **Textos:** se escriben en español dentro de `tr("…")`, con su traducción en `src/easy_capture/english.py`. Los tutoriales están en `ui/guide_text.py` y `ui/guide_text_en.py`: cambia los dos.
3. **Aspecto:** comprueba los temas claro y oscuro.
4. **README:** si cambia lo que se cuenta en él, actualiza `README.md` y `README.en.md`.
5. **Pruebas:** añade una si corriges un fallo y ejecuta las que toquen lo que has cambiado. Abren ventanas y mueven el ratón, así que no uses el equipo mientras tanto.

```powershell
$env:PYTHONPATH = "tests"
python -m unittest test_i18n            # un archivo
python -m unittest discover -s tests    # todas
```

## Licencia

Lo que aportes se publica con la misma licencia que el proyecto, [GPL-3.0 o posterior](LICENSE). Envía solo código e imágenes que puedas publicar así.

---

# Contributing

Thanks for wanting to improve Easy Capture. By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md).

## Reporting a bug or suggesting something

Open an [issue](https://github.com/Danyfg/Easy-Capture/issues), in Spanish or English. For a bug, include:

- what you did, what you expected and what happened;
- your Windows version, how many monitors you have and their scaling;
- the output of `EasyCapture.exe --selftest`.

Remove your personal data before sending a capture or that output: the output includes paths with your user name. Privacy and security bugs are reported [in private](SECURITY.md).

## Changing the code

You need 64-bit Windows 10 or 11 and Python 3.10 or later.

```powershell
python -m pip install -r requirements-dev.txt
python run_easy_capture.py
```

For a big change, discuss it in an issue first. Then:

1. Create a branch and keep each pull request to one change.
2. **Text:** the interface is written in Spanish inside `tr("…")`, with its translation in `src/easy_capture/english.py`. Tutorials live in `ui/guide_text.py` and `ui/guide_text_en.py`: change both. If you don't speak Spanish, say so in the pull request and we'll help.
3. **Looks:** check both the light and dark themes.
4. **README:** if what it describes changes, update `README.md` and `README.en.md`.
5. **Tests:** add one if you fix a bug, and run the ones that cover your change. They open windows and move the mouse, so leave the computer alone while they run.

```powershell
$env:PYTHONPATH = "tests"
python -m unittest test_i18n            # one file
python -m unittest discover -s tests    # all of them
```

## License

Your contributions are published under the project's license, [GPL-3.0 or later](LICENSE). Only send code and images you're allowed to publish that way.

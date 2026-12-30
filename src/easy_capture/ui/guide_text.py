"""Lo que cuentan los tutoriales.

En los textos, **así** va en negrita y [[Ctrl+C]] se dibuja como una tecla. Cada paso dice qué enseña el escritorio
en miniatura (preview.SCENES) mientras se lee.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..i18n import language


@dataclass(frozen=True)
class Lesson:
    title: str
    steps: tuple[tuple[str, str], ...]  # (texto, escena)
    hotkey: str = ""  # atajo global que se enseña junto al título
    actions: tuple[tuple[str, str], ...] = ()  # (texto del botón, orden): ver MainWindow._guide_action
    keys: tuple[tuple[str, str], ...] = ()  # tabla de (qué hace, teclas), debajo de los pasos
    all_hotkeys: bool = False  # la tabla son los atajos globales, tal como estén puestos


@dataclass(frozen=True)
class Topic:
    key: str
    name: str
    icon: str
    lessons: tuple[Lesson, ...]


_PRACTICE = (("Practicar con una imagen de ejemplo", "practice"),)

# La versión en inglés, con los mismos temas y pasos, está en guide_text_en.py
TOPICS: tuple[Topic, ...] = (
    Topic("start", "Primeros pasos", "sparkle", (
        Lesson("Haz tu primera captura", (
            ("Pulsa el atajo desde cualquier programa, o haz clic en **Región** en la ventana principal.", "keys"),
            ("Arrastra un rectángulo sobre lo que te interese, o haz clic en la ventana resaltada.", "region"),
            ("Ajusta los bordes si hace falta y pulsa **Guardar** o [[Intro]].", "adjust"),
            ("Ya puedes pegarla con [[Ctrl+V]]. También queda guardada en **Capturas recientes**.", "copy"),
        ), "region", (("Probar ahora", "capture:region"),)),
        Lesson("Conoce la ventana principal", (
            ("A la izquierda están las formas de capturar. Pasa el ratón por cada una y el dibujo de arriba enseña lo que hace.",
             "region"),
            ("En el centro, tus capturas recientes: con un clic se abren y con el clic derecho sale todo lo que puedes hacer con ellas.",
             "recent"),
            ("Abajo, el retardo y tres interruptores: copiar al portapapeles, sonido y ocultar datos.", "delay"),
            ("El sol o la luna, también abajo, cambia entre el tema claro y el oscuro.", "theme"),
        )),
        Lesson("Tenla siempre a mano", (
            ("Al cerrar la ventana, Easy Capture sigue en la bandeja del sistema, junto al reloj.", "tray"),
            ("Haz clic en su icono para abrir o esconder la ventana. Con el clic derecho capturas sin abrirla.", "tray"),
            ("Para que arranque con el equipo, enciende **Iniciar Easy Capture con Windows** en los ajustes.", "tray"),
            ("Para cerrarla del todo, elige **Salir** en el menú de la bandeja.", "tray"),
        ), actions=(("Ir a ese ajuste", "settings:start"),)),
    )),
    Topic("capture", "Capturar", "region", (
        Lesson("Una región", (
            ("Arrastra para elegir la zona. La lupa amplía los píxeles y las cintas te dicen cuánto mide.", "loupe"),
            ("¿Quieres una ventana o un panel? Haz clic en lo resaltado. Con la rueda se amplía o se reduce lo que se elige.",
             "window"),
            ("Retoca los bordes con el ratón. Las flechas mueven la zona y, con [[Mayús]], cambian su tamaño.", "adjust"),
            ("Elige **Copiar** ([[Ctrl+C]], sin guardar archivo), **Guardar** ([[Intro]]) o **Editar** ([[Ctrl+E]]).", "copy"),
            ("La próxima vez, [[R]] recupera la última zona. [[Esc]] cancela.", "region"),
        ), "region", (("Probar ahora", "capture:region"),)),
        Lesson("Una forma libre", (
            ("Haz clic en el lazo de la fila **Región**. También puedes pulsar la barra espaciadora mientras eliges una región.",
             "region"),
            ("Dibuja el contorno con el ratón y suelta.", "freeform"),
            ("Lo que queda fuera del contorno sale transparente.", "freeform"),
        ), "freeform", (("Probar ahora", "capture:freeform"),)),
        Lesson("La pantalla completa", (
            ("Captura al momento todo lo que se ve.", "fullscreen"),
            ("Si tienes varios monitores, en los ajustes eliges si salen todos o solo el que tiene el ratón.", "monitors"),
        ), "fullscreen", (("Probar ahora", "capture:fullscreen"), ("Ir a ese ajuste", "settings:capture"))),
        Lesson("La ventana activa", (
            ("Deja delante la ventana que quieras capturar.", "window"),
            ("Pulsa el atajo: sale solo esa ventana, sin sombra ni nada de lo que hay alrededor.", "window"),
        ), "window", (("Probar ahora", "capture:window"),)),
        Lesson("Con unos segundos de margen", (
            ("Elige el **Retardo** abajo, en la ventana principal: 1, 3, 5 o 10 segundos.", "delay"),
            ("Empieza la captura y prepara la pantalla mientras tanto: abre un menú, coloca el ratón…", "delay"),
            ("Si quieres que salga el puntero, enciende **Incluir el puntero del ratón** en los ajustes.", "cursor"),
        ), actions=(("Ir a ese ajuste", "settings:capture"),)),
    )),
    Topic("scroll", "Páginas enteras", "page", (
        Lesson("Una página web, de arriba abajo", (
            ("Deja la página delante, ya cargada y, si puede ser, con la ventana maximizada.", "scroll"),
            ("Pulsa el atajo. O haz clic en **Pantalla con scroll** y vuelve a la página antes de 3 segundos.", "delay"),
            ("No muevas el ratón ni cambies de ventana: baja sola y va uniendo los trozos.", "scroll"),
            ("Al terminar tienes una sola imagen con toda la página.", "recent"),
        ), "browser_page", (("Probar ahora", "capture:scroll"),)),
        Lesson("Un PDF, un Word u otro documento", (
            ("Se hace igual: deja el documento delante y pulsa el atajo.", "scroll"),
            ("Si la ventana tiene varios paneles, deja el ratón sobre el que quieras capturar.", "cursor"),
            ("Sale solo el documento, sin menús ni barras. Los muy largos se cortan hacia la página 25.", "scroll"),
        ), "browser_page"),
        Lesson("Si no sale como esperabas", (
            ("**Se cancela:** mover el ratón o cambiar de ventana detiene la captura.", "cursor"),
            ("**Se repite o falta un trozo:** suele ser por menús fijos o animaciones. Espera a que cargue todo y maximiza la ventana.",
             "scroll"),
            ("**No encuentra la página:** en el menú de la bandeja, **Abrir modo captura** abre un navegador aparte que "
             "captura la página entera sin moverla.", "tray"),
        )),
    )),
    Topic("video", "Grabar vídeo", "video", (
        Lesson("Graba la pantalla", (
            ("Haz clic en **Grabar vídeo** y elige **Pantalla completa** o **Una región**.", "video"),
            ("Enciende el **Sonido del equipo**, el **Micrófono**, los dos o ninguno.", "audio"),
            ("Pulsa **Empezar a grabar**. En los controles puedes hacer una pausa; no salen en el vídeo.", "video"),
            ("Para terminar, pulsa **Detener** o repite el atajo. Se guarda en MP4 con tus capturas.", "recent"),
        ), "video", (("Probar ahora", "record"),)),
        Lesson("Corta, ordena y silencia", (
            ("Haz clic en un vídeo de **Capturas recientes** para abrirlo en su editor.", "recent"),
            ("Lleva el cursor a un punto y pulsa **Dividir** ([[S]]). [[Espacio]] reproduce, y [[←]] y [[→]] van imagen a imagen.", "timeline"),
            ("Arrastra los bordes amarillos de un clip para acortarlo, o el clip entero para cambiarlo de sitio.", "timeline"),
            ("**Silenciar** ([[M]]) quita el sonido al clip elegido y **Quitar clip** ([[Supr]]) lo borra.", "timeline"),
            ("**Guardar copia** crea un vídeo nuevo: el original no cambia.", "timeline"),
        )),
        Lesson("Silencia o cambia solo una parte", (
            ("Pulsa **Seleccionar** ([[P]]) y arrastra sobre la línea de tiempo, de donde empieza a donde acaba.", "timeline"),
            ("Si no queda justa, mueve sus bordes amarillos.", "timeline"),
            ("Pulsa **Silenciar** ([[M]]): solo se queda sin sonido esa parte. También puedes acelerarla o quitarla.", "timeline"),
            ("Sin el botón: arrastra con [[Mayús]] pulsada. [[Esc]] deja de seleccionar.", "timeline"),
        )),
        Lesson("Oculta una parte del vídeo", (
            ("Pulsa **Desenfocar** ([[D]]) y arrastra sobre lo que no deba verse. Se tapa durante todo ese clip o la parte seleccionada.", "sensitive"),
            ("Mueve la zona o cambia su tamaño sobre la imagen. No sigue lo que se mueve: para eso, divide y pon otra.", "sensitive"),
            ("Su barra, debajo de los clips, dice cuándo se tapa: arrastra los extremos para ajustarlo.", "timeline"),
            ("Para contraseñas y números elige **Tapar**: es lo más seguro. También puedes **Pixelar**.", "sensitive"),
        )),
        Lesson("Velocidad y fotogramas", (
            ("El botón ×1 acelera o ralentiza el clip elegido, sin cambiar el tono de la voz.", "timeline"),
            ("Va bien para pasar deprisa las esperas: divide, elige esa parte y ponla a ×4.", "timeline"),
            ("La cámara ([[C]]) guarda la imagen que ves como una captura y la abre para añadir flechas o textos.", "marks"),
        )),
        Lesson("Conviértelo en un GIF", (
            ("Haz clic derecho en el vídeo, en **Capturas recientes**.", "recent"),
            ("Elige **Exportar como** y después el formato GIF.", "export"),
            ("El GIF no lleva sonido y mide como mucho 960 píxeles de ancho. Va mejor con vídeos cortos.", "export"),
        )),
    )),
    Topic("after", "Después de capturar", "layers", (
        Lesson("El aviso de la esquina", (
            ("Tras cada captura aparece un aviso con la miniatura. No interrumpe lo que estés escribiendo.", "toast"),
            ("Desde él puedes **Copiar**, **Editar**, **Fijar** o **Abrir carpeta**.", "toast"),
            ("Si te molesta, apaga **Mostrar notificación** en los ajustes. Las capturas se guardan igual.", "toast"),
        ), actions=(("Ir a ese ajuste", "settings:capture"),)),
        Lesson("Déjala fija encima de todo", (
            ("Pulsa **Fijar** en el aviso, la chincheta del editor o **Fijar en pantalla** en el clic derecho.", "pin"),
            ("La captura flota sobre las demás ventanas: arrástrala a donde no moleste.", "pin"),
            ("La rueda cambia su tamaño, y [[Ctrl]] con la rueda, la transparencia. [[Esc]] la quita.", "pin"),
        )),
        Lesson("Expórtala o imprímela", (
            ("Haz clic derecho en una captura y elige **Exportar como**: PDF, JPG, WebP o PNG.", "export"),
            ("En PDF y en papel, las capturas largas se reparten en páginas A4.", "export"),
            ("**Imprimir…** está en ese mismo menú. En el editor, [[Ctrl+P]].", "export"),
        )),
        Lesson("Encuentra y borra archivos", (
            ("**Abrir carpeta**, encima de las capturas recientes, te lleva a donde se guarda todo.", "recent"),
            ("Esa carpeta se cambia en los ajustes, en **Carpeta de destino**.", "recent"),
            ("Lo que eliminas va a la papelera de reciclaje, así que puedes recuperarlo.", "recent"),
        ), actions=(("Abrir la carpeta", "folder"), ("Ir a ese ajuste", "settings:capture"))),
    )),
    Topic("editor", "Editor", "pen", (
        Lesson("Señala lo importante", (
            ("Haz clic en una captura para abrirla. Las herramientas están a la izquierda y sus opciones, arriba.", "marks"),
            ("Elige **Flecha** ([[F]]) o **Rectángulo** ([[R]]) y arrastra. Con [[Mayús]] salen rectas o cuadrados.", "marks"),
            ("**Numeración** ([[N]]) pone 1, 2, 3… con cada clic: va muy bien para explicar pasos.", "marks"),
            ("**Foco** ([[K]]) oscurece todo menos lo que elijas.", "region"),
        ), actions=_PRACTICE),
        Lesson("Escribe encima", (
            ("Con **Texto** ([[T]]), haz clic donde quieras y escribe.", "text"),
            ("**Bocadillo** ([[B]]) y **Caja de texto** ([[C]]) se dibujan arrastrando.", "marks"),
            ("[[Esc]] o un clic fuera terminan de escribir. Con **Seleccionar**, un doble clic corrige un texto.", "text"),
        ), actions=_PRACTICE),
        Lesson("Mueve, corrige y borra", (
            ("Con **Seleccionar** ([[V]]), haz clic en una anotación para moverla o cambiar su tamaño, color y grosor.", "adjust"),
            ("[[Ctrl+D]] la duplica y [[Supr]] la quita. Con el clic derecho la pones delante o detrás de otras.", "marks"),
            ("[[Ctrl+Z]] deshace y [[Ctrl+Y]] rehace. El **Borrador** ([[E]]) quita lo que toques.", "marks"),
        ), actions=_PRACTICE),
        Lesson("Recorta, gira y añade imágenes", (
            ("Con **Recortar** ([[X]]), arrastra la zona, ajusta los bordes y pulsa [[Intro]]. Arriba puedes fijar la proporción.",
             "adjust"),
            ("En **Imagen** puedes girar ([[Ctrl+R]]) y voltear ([[Ctrl+H]]). Las anotaciones la acompañan.", "window"),
            ("[[Ctrl+V]] pone encima la imagen que tengas copiada. También puedes arrastrar un archivo.", "join"),
        ), actions=_PRACTICE),
        Lesson("Ponle un fondo", (
            ("Abre **Fondo** y elige un color, un degradado o transparente.", "backdrop"),
            ("Ajusta el margen, las esquinas y la sombra: la captura queda lista para una presentación.", "backdrop"),
            ("**Quitar** la deja como estaba.", "window"),
        ), actions=_PRACTICE),
        Lesson("Guarda y sigue otro día", (
            ("[[Ctrl+S]] guarda los cambios y [[Ctrl+C]] copia la imagen con todo lo que lleva encima.", "copy"),
            ("Al volver a abrirla, las anotaciones y el fondo se pueden cambiar o quitar.", "marks"),
            ("Lo recortado, pixelado, desenfocado o tapado es definitivo al cerrar el editor: no se guarda lo que había debajo.",
             "sensitive"),
        )),
        Lesson("Edita cualquier imagen", (
            ("Haz clic en **Abrir imagen** o arrastra un archivo a la ventana principal.", "recent"),
            ("Para una imagen copiada, usa **Editar la imagen copiada** en el menú de la bandeja.", "tray"),
            ("Se trabaja sobre una copia: el archivo original no cambia.", "copy"),
        ), actions=(("Abrir una imagen", "image"), ("Editar la imagen copiada", "clipboard"))),
    )),
    Topic("hide", "Ocultar datos", "shield", (
        Lesson("Tápalos con un clic", (
            ("Abre la captura en el editor y pulsa el escudo, **Ocultar datos**.", "sensitive"),
            ("Busca correos, teléfonos, tarjetas, cuentas, contraseñas, nombres… y los tapa. Todo en tu equipo, sin internet.",
             "sensitive"),
            ("Revisa siempre el resultado: puede escaparse algo. Lo que falte, tápalo con **Tapar** ([[S]]).", "loupe"),
        ), actions=_PRACTICE),
        Lesson("Tápalos en cada captura", (
            ("Enciende **Ocultar datos** abajo, en la ventana principal.", "sensitive"),
            ("Se tapan antes de guardar y de copiar. Tarda unos segundos más y la original no se conserva.", "copy"),
            ("No se aplica a los vídeos.", "video"),
        )),
        Lesson("Elige qué se oculta", (
            ("En los ajustes, enciende o apaga cada tipo de dato: correos, teléfonos, tarjetas…", "sensitive"),
            ("Añade las palabras que quieras ocultar siempre: tu nombre, tu calle, tu empresa.", "sensitive"),
            ("Decide si se tapan con color, que es lo más seguro, o se pixelan.", "sensitive"),
        ), actions=(("Ir a esos ajustes", "settings:sensitive"),)),
        Lesson("Tapar, pixelar o desenfocar", (
            ("**Tapar** ([[S]]) pone un color sólido. Úsalo siempre para contraseñas y números.", "sensitive"),
            ("**Pixelar** ([[P]]) y **Desenfocar** ([[D]]) disimulan: van bien para caras y fondos.", "loupe"),
            ("Con **Lo de fuera** se oculta todo menos la zona que marques.", "region"),
        ), actions=_PRACTICE),
    )),
    Topic("join", "Unir capturas", "join", (
        Lesson("Varias capturas en una", (
            ("Haz clic en **Unir capturas**, encima de las recientes.", "recent"),
            ("Haz clic en cada una, en el orden en que deban salir. El número te lo recuerda.", "join"),
            ("Abajo, elige si van en columna o en fila, juntas o separadas.", "join"),
            ("Pulsa **Unir**: se crea una imagen nueva y las originales no cambian.", "join"),
        ), actions=(("Unir capturas", "join"),)),
        Lesson("Con archivos y más opciones", (
            ("Mientras eliges, abre los tres puntos de la barra.", "join"),
            ("Ahí puedes añadir archivos de tu equipo, igualar los tamaños y cambiar la separación y el fondo.", "join"),
        )),
    )),
    Topic("read", "Texto, QR y colores", "ocr", (
        Lesson("Copia el texto de una imagen", (
            ("Haz clic derecho en una captura y elige **Copiar texto…** o, en el editor, usa el botón del grupo **Leer**.", "text"),
            ("Revisa el texto, corrige lo que haga falta y pulsa **Copiar todo**.", "text"),
            ("Usa el lector de Windows: la imagen no sale de tu equipo.", "text"),
        ), actions=_PRACTICE),
        Lesson("Lee un código QR", (
            ("Haz clic derecho en la captura y elige **Leer código QR…**, o usa el botón del editor.", "qr"),
            ("Verás lo que contiene y a qué sitio lleva de verdad.", "qr"),
            ("Tú decides si copiarlo o abrirlo: nunca se abre solo.", "qr"),
        ), actions=_PRACTICE),
        Lesson("Copia un color de la pantalla", (
            ("Abre el **Cuentagotas** y mueve la lupa hasta el píxel. Las flechas afinan de uno en uno.", "color"),
            ("Con un clic se copia el código HEX.", "color"),
            ("El aviso permite copiar también el RGB.", "toast"),
        ), "color", (("Probar ahora", "capture:color"),)),
    )),
    Topic("keys", "Atajos", "keyboard", (
        Lesson("Desde cualquier programa", (), actions=(("Cambiar los atajos", "settings:keys"),), all_hotkeys=True),
        Lesson("Cámbialos a tu gusto", (
            ("En los ajustes, haz clic en un atajo y pulsa la nueva combinación. Debe llevar Ctrl, Alt o Win.", "keys"),
            ("Si otro programa ya la usa, Easy Capture te avisa y se queda la de antes.", "keys"),
            ("También puedes apagarlos todos con **Activar atajos globales**.", "keys"),
        ), actions=(("Ir a los atajos", "settings:keys"),)),
        Lesson("Al elegir una región", (), keys=(
            ("Mover la zona", "Flechas"), ("Cambiar su tamaño", "Mayús+Flechas"), ("De 10 en 10", "Ctrl+Flechas"),
            ("Repetir la última", "R"), ("Rectángulo o forma libre", "Espacio"), ("Copiar", "Ctrl+C"), ("Guardar", "Intro"),
            ("Editar", "Ctrl+E"), ("Cancelar", "Esc"))),
        Lesson("Herramientas del editor", (), keys=(
            ("Seleccionar", "V"), ("Borrador", "E"), ("Flecha", "F"), ("Rectángulo", "R"), ("Elipse", "O"), ("Línea", "I"),
            ("Lápiz", "L"), ("Marcador", "M"), ("Numeración", "N"), ("Foco", "K"), ("Texto", "T"), ("Bocadillo", "B"),
            ("Caja de texto", "C"), ("Pixelar", "P"), ("Desenfocar", "D"), ("Tapar", "S"), ("Recortar", "X"))),
        Lesson("Órdenes del editor", (), keys=(
            ("Guardar", "Ctrl+S"), ("Copiar", "Ctrl+C"), ("Pegar una imagen", "Ctrl+V"), ("Imprimir", "Ctrl+P"),
            ("Deshacer", "Ctrl+Z"), ("Rehacer", "Ctrl+Y"), ("Duplicar", "Ctrl+D"), ("Quitar", "Supr"),
            ("Subir una capa", "Ctrl+RePág"), ("Bajar una capa", "Ctrl+AvPág"), ("Girar a la derecha", "Ctrl+R"),
            ("Voltear", "Ctrl+H"), ("Acercar o alejar", "Ctrl+Rueda"), ("Cancelar o cerrar", "Esc"))),
    )),
)


def topics() -> tuple[Topic, ...]:
    """Los tutoriales en el idioma en uso."""
    if language() == "en":
        from .guide_text_en import TOPICS as english

        return english
    return TOPICS

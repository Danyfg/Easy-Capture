"""Los tutoriales en inglés: los mismos temas, lecciones, escenas y botones que guide_text.py (lo comprueban las pruebas)."""
from __future__ import annotations

from .guide_text import Lesson, Topic

_PRACTICE = (("Practice with a sample image", "practice"),)

TOPICS: tuple[Topic, ...] = (
    Topic("start", "Getting started", "sparkle", (
        Lesson("Take your first capture", (
            ("Press the shortcut from any program, or click **Region** in the main window.", "keys"),
            ("Drag a rectangle over what you're interested in, or click the highlighted window.", "region"),
            ("Adjust the edges if needed and press **Save** or [[Enter]].", "adjust"),
            ("You can now paste it with [[Ctrl+V]]. It's also saved in **Recent captures**.", "copy"),
        ), "region", (("Try it now", "capture:region"),)),
        Lesson("Get to know the main window", (
            ("On the left are the ways to capture. Hover over each one and the drawing above shows what it does.",
             "region"),
            ("In the middle, your recent captures: click to open them, or right-click to see everything you can do with them.",
             "recent"),
            ("At the bottom, the delay and three switches: copy to clipboard, sound and hide data.", "delay"),
            ("The sun or moon, also at the bottom, switches between the light and dark themes.", "theme"),
        )),
        Lesson("Keep it always at hand", (
            ("When you close the window, Easy Capture stays in the system tray, next to the clock.", "tray"),
            ("Click its icon to show or hide the window. Right-click it to capture without opening it.", "tray"),
            ("To have it start with your computer, turn on **Start Easy Capture with Windows** in the settings.", "tray"),
            ("To close it completely, choose **Quit** in the tray menu.", "tray"),
        ), actions=(("Go to that setting", "settings:start"),)),
    )),
    Topic("capture", "Capturing", "region", (
        Lesson("A region", (
            ("Drag to choose the area. The magnifier enlarges the pixels and the tapes tell you how big it is.", "loupe"),
            ("Want a window or a panel? Click what's highlighted. The wheel makes the selection larger or smaller.",
             "window"),
            ("Fine-tune the edges with the mouse. The arrow keys move the area and, with [[Shift]], resize it.", "adjust"),
            ("Choose **Copy** ([[Ctrl+C]], without saving a file), **Save** ([[Enter]]) or **Edit** ([[Ctrl+E]]).", "copy"),
            ("Next time, [[R]] brings back the last area. [[Esc]] cancels.", "region"),
        ), "region", (("Try it now", "capture:region"),)),
        Lesson("A freeform shape", (
            ("Click the lasso in the **Region** row. You can also press the space bar while choosing a region.",
             "region"),
            ("Draw the outline with the mouse and release.", "freeform"),
            ("Everything outside the outline becomes transparent.", "freeform"),
        ), "freeform", (("Try it now", "capture:freeform"),)),
        Lesson("The full screen", (
            ("Instantly captures everything you see.", "fullscreen"),
            ("If you have several monitors, choose in the settings whether to capture them all or only the one with the mouse.", "monitors"),
        ), "fullscreen", (("Try it now", "capture:fullscreen"), ("Go to that setting", "settings:capture"))),
        Lesson("The active window", (
            ("Bring the window you want to capture to the front.", "window"),
            ("Press the shortcut: you get just that window, without its shadow or anything around it.", "window"),
        ), "window", (("Try it now", "capture:window"),)),
        Lesson("With a few seconds to spare", (
            ("Choose the **Delay** at the bottom of the main window: 1, 3, 5 or 10 seconds.", "delay"),
            ("Start the capture and set up the screen in the meantime: open a menu, place the mouse…", "delay"),
            ("If you want the pointer to show, turn on **Include the mouse pointer** in the settings.", "cursor"),
        ), actions=(("Go to that setting", "settings:capture"),)),
    )),
    Topic("scroll", "Whole pages", "page", (
        Lesson("A web page, from top to bottom", (
            ("Keep the page in front, fully loaded and, if possible, with the window maximized.", "scroll"),
            ("Press the shortcut. Or click **Scrolling capture** and go back to the page within 3 seconds.", "delay"),
            ("Don't move the mouse or switch windows: it scrolls down by itself and joins the pieces.", "scroll"),
            ("When it finishes, you have a single image of the whole page.", "recent"),
        ), "browser_page", (("Try it now", "capture:scroll"),)),
        Lesson("A PDF, a Word file or another document", (
            ("It works the same way: keep the document in front and press the shortcut.", "scroll"),
            ("If the window has several panels, leave the mouse over the one you want to capture.", "cursor"),
            ("You get just the document, without menus or bars. Very long ones are cut at around page 25.", "scroll"),
        ), "browser_page"),
        Lesson("If it doesn't turn out as expected", (
            ("**It cancels:** moving the mouse or switching windows stops the capture.", "cursor"),
            ("**Something repeats or is missing:** usually due to fixed menus or animations. Wait for everything to load and maximize the window.",
             "scroll"),
            ("**It can't find the page:** in the tray menu, **Open capture mode** opens a separate browser that "
             "captures the whole page without moving it.", "tray"),
        )),
    )),
    Topic("video", "Recording video", "video", (
        Lesson("Record the screen", (
            ("Click **Record video** and choose **Full screen** or **A region**.", "video"),
            ("Turn on **Computer sound**, the **Microphone**, both or neither.", "audio"),
            ("Press **Start recording**. You can pause from the controls; they don't appear in the video.", "video"),
            ("To finish, press **Stop** or use the shortcut again. It's saved as MP4 with your captures.", "recent"),
        ), "video", (("Try it now", "record"),)),
        Lesson("Cut, rearrange and mute", (
            ("Click a video in **Recent captures** to open it in its editor.", "recent"),
            ("Move the playhead to a point and press **Split** ([[S]]). [[Space]] plays, and [[←]] and [[→]] go frame by frame.", "timeline"),
            ("Drag a clip's yellow edges to shorten it, or the whole clip to move it somewhere else.", "timeline"),
            ("**Mute** ([[M]]) silences the selected clip and **Remove clip** ([[Del]]) deletes it.", "timeline"),
            ("**Save copy** creates a new video: the original doesn't change.", "timeline"),
        )),
        Lesson("Mute or change just one part", (
            ("Press **Select** ([[P]]) and drag over the timeline, from where it starts to where it ends.", "timeline"),
            ("If it isn't quite right, move its yellow edges.", "timeline"),
            ("Press **Mute** ([[M]]): only that part goes silent. You can also speed it up or remove it.", "timeline"),
            ("Without the button: drag while holding [[Shift]]. [[Esc]] clears the selection.", "timeline"),
        )),
        Lesson("Hide part of the video", (
            ("Press **Blur** ([[D]]) and drag over what shouldn't be seen. It's hidden for the whole of that clip or the selected part.", "sensitive"),
            ("Move or resize the area on the image. It doesn't follow moving things: for that, split and add another.", "sensitive"),
            ("Its bar, below the clips, shows when it's hidden: drag the ends to adjust it.", "timeline"),
            ("For passwords and numbers choose **Cover**: it's the safest. You can also **Pixelate**.", "sensitive"),
        )),
        Lesson("Speed and frames", (
            ("The ×1 button speeds up or slows down the selected clip, without changing the pitch of the voice.", "timeline"),
            ("It's great for skipping through waits: split, select that part and set it to ×4.", "timeline"),
            ("The camera ([[C]]) saves the frame you see as a capture and opens it so you can add arrows or text.", "marks"),
        )),
        Lesson("Turn it into a GIF", (
            ("Right-click the video in **Recent captures**.", "recent"),
            ("Choose **Export as** and then the GIF format.", "export"),
            ("GIFs have no sound and are 960 pixels wide at most. They work best with short videos.", "export"),
        )),
    )),
    Topic("after", "After capturing", "layers", (
        Lesson("The notice in the corner", (
            ("After each capture, a notice with the thumbnail appears. It doesn't interrupt what you're typing.", "toast"),
            ("From it you can **Copy**, **Edit**, **Pin** or **Open folder**.", "toast"),
            ("If it bothers you, turn off **Show notification** in the settings. Captures are saved all the same.", "toast"),
        ), actions=(("Go to that setting", "settings:capture"),)),
        Lesson("Pin it on top of everything", (
            ("Press **Pin** in the notice, the pushpin in the editor or **Pin to screen** in the right-click menu.", "pin"),
            ("The capture floats above the other windows: drag it wherever it's out of the way.", "pin"),
            ("The wheel changes its size and, with [[Ctrl]], its transparency. [[Esc]] removes it.", "pin"),
        )),
        Lesson("Export or print it", (
            ("Right-click a capture and choose **Export as**: PDF, JPG, WebP or PNG.", "export"),
            ("In PDF and on paper, long captures are split into A4 pages.", "export"),
            ("**Print…** is in that same menu. In the editor, [[Ctrl+P]].", "export"),
        )),
        Lesson("Find and delete files", (
            ("**Open folder**, above the recent captures, takes you to where everything is saved.", "recent"),
            ("You can change that folder in the settings, under **Destination folder**.", "recent"),
            ("Whatever you delete goes to the Recycle Bin, so you can get it back.", "recent"),
        ), actions=(("Open the folder", "folder"), ("Go to that setting", "settings:capture"))),
    )),
    Topic("editor", "Editor", "pen", (
        Lesson("Point out what matters", (
            ("Click a capture to open it. The tools are on the left and their options, at the top.", "marks"),
            ("Choose **Arrow** ([[F]]) or **Rectangle** ([[R]]) and drag. Hold [[Shift]] for straight lines or squares.", "marks"),
            ("**Numbering** ([[N]]) adds 1, 2, 3… with each click: great for explaining steps.", "marks"),
            ("**Spotlight** ([[K]]) dims everything except what you choose.", "region"),
        ), actions=_PRACTICE),
        Lesson("Write on it", (
            ("With **Text** ([[T]]), click wherever you want and type.", "text"),
            ("**Speech bubble** ([[B]]) and **Text box** ([[C]]) are drawn by dragging.", "marks"),
            ("[[Esc]] or a click outside finishes the text. With **Select**, double-click to correct it.", "text"),
        ), actions=_PRACTICE),
        Lesson("Move, correct and delete", (
            ("With **Select** ([[V]]), click an annotation to move it or change its size, color and thickness.", "adjust"),
            ("[[Ctrl+D]] duplicates it and [[Del]] removes it. Right-click to put it in front of or behind others.", "marks"),
            ("[[Ctrl+Z]] undoes and [[Ctrl+Y]] redoes. The **Eraser** ([[E]]) removes whatever you touch.", "marks"),
        ), actions=_PRACTICE),
        Lesson("Crop, rotate and add images", (
            ("With **Crop** ([[X]]), drag the area, adjust the edges and press [[Enter]]. You can lock the ratio at the top.",
             "adjust"),
            ("In **Image** you can rotate ([[Ctrl+R]]) and flip ([[Ctrl+H]]). The annotations go with it.", "window"),
            ("[[Ctrl+V]] places the image you've copied on top. You can also drag in a file.", "join"),
        ), actions=_PRACTICE),
        Lesson("Give it a background", (
            ("Open **Background** and choose a color, a gradient or transparent.", "backdrop"),
            ("Adjust the margin, corners and shadow: the capture is ready for a presentation.", "backdrop"),
            ("**Remove** leaves it as it was.", "window"),
        ), actions=_PRACTICE),
        Lesson("Save and carry on another day", (
            ("[[Ctrl+S]] saves the changes and [[Ctrl+C]] copies the image with everything on it.", "copy"),
            ("When you open it again, the annotations and the background can be changed or removed.", "marks"),
            ("Anything cropped, pixelated, blurred or covered is final once you close the editor: what was underneath isn't kept.",
             "sensitive"),
        )),
        Lesson("Edit any image", (
            ("Click **Open image** or drag a file onto the main window.", "recent"),
            ("For a copied image, use **Edit the copied image** in the tray menu.", "tray"),
            ("You work on a copy: the original file doesn't change.", "copy"),
        ), actions=(("Open an image", "image"), ("Edit the copied image", "clipboard"))),
    )),
    Topic("hide", "Hiding data", "shield", (
        Lesson("Cover it with one click", (
            ("Open the capture in the editor and press the shield, **Hide data**.", "sensitive"),
            ("It finds emails, phone numbers, cards, accounts, passwords, names… and covers them. All on your computer, offline.",
             "sensitive"),
            ("Always check the result: something may slip through. Cover whatever is missing with **Cover** ([[S]]).", "loupe"),
        ), actions=_PRACTICE),
        Lesson("Cover it in every capture", (
            ("Turn on **Hide data** at the bottom of the main window.", "sensitive"),
            ("It's covered before saving and copying. It takes a few more seconds and the original isn't kept.", "copy"),
            ("It doesn't apply to videos.", "video"),
        )),
        Lesson("Choose what to hide", (
            ("In the settings, turn each type of data on or off: emails, phone numbers, cards…", "sensitive"),
            ("Add the words you always want to hide: your name, your street, your company.", "sensitive"),
            ("Decide whether to cover them with color, which is the safest, or pixelate them.", "sensitive"),
        ), actions=(("Go to those settings", "settings:sensitive"),)),
        Lesson("Cover, pixelate or blur", (
            ("**Cover** ([[S]]) adds a solid color. Always use it for passwords and numbers.", "sensitive"),
            ("**Pixelate** ([[P]]) and **Blur** ([[D]]) disguise: good for faces and backgrounds.", "loupe"),
            ("With **Outside**, everything is hidden except the area you mark.", "region"),
        ), actions=_PRACTICE),
    )),
    Topic("join", "Joining captures", "join", (
        Lesson("Several captures in one", (
            ("Click **Join captures**, above the recent ones.", "recent"),
            ("Click each one in the order they should appear. The number reminds you.", "join"),
            ("At the bottom, choose whether they go in a column or a row, together or spaced.", "join"),
            ("Press **Join**: a new image is created and the originals don't change.", "join"),
        ), actions=(("Join captures", "join"),)),
        Lesson("With files and more options", (
            ("While you're choosing, open the three dots on the bar.", "join"),
            ("There you can add files from your computer, match the sizes and change the spacing and background.", "join"),
        )),
    )),
    Topic("read", "Text, QR and colors", "ocr", (
        Lesson("Copy the text in an image", (
            ("Right-click a capture and choose **Copy text…** or, in the editor, use the button in the **Read** group.", "text"),
            ("Check the text, correct whatever needs it and press **Copy all**.", "text"),
            ("It uses the Windows reader: the image never leaves your computer.", "text"),
        ), actions=_PRACTICE),
        Lesson("Read a QR code", (
            ("Right-click the capture and choose **Read QR code…**, or use the button in the editor.", "qr"),
            ("You'll see what it contains and which site it really goes to.", "qr"),
            ("You decide whether to copy or open it: it never opens by itself.", "qr"),
        ), actions=_PRACTICE),
        Lesson("Copy a color from the screen", (
            ("Open the **Color picker** and move the magnifier to the pixel. The arrow keys move it one pixel at a time.", "color"),
            ("One click copies the HEX code.", "color"),
            ("The notice also lets you copy the RGB.", "toast"),
        ), "color", (("Try it now", "capture:color"),)),
    )),
    Topic("keys", "Shortcuts", "keyboard", (
        Lesson("From any program", (), actions=(("Change the shortcuts", "settings:keys"),), all_hotkeys=True),
        Lesson("Make them your own", (
            ("In the settings, click a shortcut and press the new combination. It must include Ctrl, Alt or Win.", "keys"),
            ("If another program already uses it, Easy Capture tells you and keeps the previous one.", "keys"),
            ("You can also turn them all off with the **Global shortcuts** switch.", "keys"),
        ), actions=(("Go to the shortcuts", "settings:keys"),)),
        Lesson("When choosing a region", (), keys=(
            ("Move the area", "Arrows"), ("Resize it", "Shift+Arrows"), ("10 at a time", "Ctrl+Arrows"),
            ("Repeat the last one", "R"), ("Rectangle or freeform", "Space"), ("Copy", "Ctrl+C"), ("Save", "Enter"),
            ("Edit", "Ctrl+E"), ("Cancel", "Esc"))),
        Lesson("Editor tools", (), keys=(
            ("Select", "V"), ("Eraser", "E"), ("Arrow", "F"), ("Rectangle", "R"), ("Ellipse", "O"), ("Line", "I"),
            ("Pencil", "L"), ("Highlighter", "M"), ("Numbering", "N"), ("Spotlight", "K"), ("Text", "T"), ("Speech bubble", "B"),
            ("Text box", "C"), ("Pixelate", "P"), ("Blur", "D"), ("Cover", "S"), ("Crop", "X"))),
        Lesson("Editor commands", (), keys=(
            ("Save", "Ctrl+S"), ("Copy", "Ctrl+C"), ("Paste an image", "Ctrl+V"), ("Print", "Ctrl+P"),
            ("Undo", "Ctrl+Z"), ("Redo", "Ctrl+Y"), ("Duplicate", "Ctrl+D"), ("Remove", "Del"),
            ("Bring forward", "Ctrl+PgUp"), ("Send backward", "Ctrl+PgDn"), ("Rotate right", "Ctrl+R"),
            ("Flip", "Ctrl+H"), ("Zoom in or out", "Ctrl+Wheel"), ("Cancel or close", "Esc"))),
    )),
)

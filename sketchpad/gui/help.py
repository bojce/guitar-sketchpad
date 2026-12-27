# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The Help window: topics on the left, text on the right. And About, with the licence."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QPlainTextEdit, QPushButton, QTextBrowser, QVBoxLayout)

from .. import VERSION_NAME
from ..i18n import language, tr
from . import theme

APP = Path(__file__).resolve().parents[2]
LIBRARIES = [("Python", "PSF"), ("Qt / PySide6", "LGPL 3"), ("NumPy", "BSD"), ("SciPy", "BSD"), ("Matplotlib", "PSF / BSD"),
             ("sounddevice, PortAudio", "MIT"), ("soundfile", "BSD"), ("libsndfile, mpg123, LAME", "LGPL"), ("FLAC, Ogg, Vorbis, Opus", "BSD"),
             ("pyloudnorm", "MIT"), ("ONNX Runtime", "MIT"), ("NVIDIA NeMo Conformer, sherpa-onnx", "CC BY 4.0, Apache 2.0")]


def topics() -> list[tuple[str, list[str]]]:
    """[(title, paragraphs)]; a paragraph that starts with '- ' is a line of a list, with '## ' a heading."""
    return [
        (tr("First steps"), [
            tr("Guitar SketchPad is for the moment when a riff, an idea or a melody appears and you want to play it and keep it quickly. You record freely, without a click, "
               "and the program finds the tempo and adds basic drums that follow you. Then you add a second guitar, a bass or a vocal, hear how it would really "
               "sound, and in the end export everything."),
            "## " + tr("Your first jam"),
            "- " + tr("<b>Options &gt; Audio device:</b> choose the sound card your guitar is plugged into and play. The level should move and stay out of the red."),
            "- " + tr("Press <b>Record</b>, play, press <b>Stop</b>."),
            "- " + tr("Press <b>Find tempo</b>, then <b>Add drums</b>. If the tempo is half or double, press \u00f72 or \u00d72."),
            "- " + tr("Press <b>Record</b> again and play over what is already there."),
            "- " + tr("Press <b>Export</b> when you want the files."),
            tr("There is no Save button: everything is saved as you go. A jam is an ordinary folder in <b>Jams</b>, in your Music folder. "
               "<b>Options &gt; Folder for new jams</b> changes the place."),
            "## " + tr("The look of the window"),
            tr("<b>Options &gt; Look:</b> Retro is a desk with keys, needle meters and knobs, Modern is plain and flat. Both can be light, dark or as the system."),
            tr("In the retro look the pressed keys stay down and light up, and Stop lets them out. The lamp beside Loop shows that the loop is on. "
               "In the modern look Play and Record turn into Stop while they work."),
        ]),
        (tr("Recording"), [
            "- " + tr("<b>From where:</b> click in the tracks first and the recording starts at that point."),
            "- " + tr("<b>Which instrument:</b> Guitar and Bass are one click away, the rest is behind the third button (More). "
                      "A click on the picture of the instrument on a track changes it whenever you like. The instrument also decides the starting level, the colour and the tuning of the tab."),
            "- " + tr("<b>Mono or Stereo:</b> one cable is Mono. Choose Stereo when your pedal or amp sends a stereo sound through two cables."),
            "- " + tr("<b>Hearing yourself:</b> listen to your guitar directly from the audio card (direct monitoring). The program plays only what is already recorded, so there is no delay."),
            "- " + tr("<b>The new recording is late or early:</b> Options &gt; Timing of new takes. For one recording, use Edit &gt; Align two recordings."),
            "## " + tr("The last 60 seconds"),
            tr("The program always keeps the last minute of what you play, only in the computer's memory. When something good happens and nobody "
               "pressed Record, click <b>To track</b> (the arrow beside the counter), or press <b>K</b>, and it becomes a track. The button <b>Keep</b> turns this on and off, and so "
               "does Options &gt; Keep the last 60 seconds."),
            "## " + tr("Several inputs at once (experimental)"),
            tr("With a mixer or a multichannel sound card (more than two inputs), Options &gt; Audio device offers <b>Record several inputs at once</b>. Every "
               "input becomes its own track. Choose the card by its own name. This has not been tried with a real card yet, and there is no guarantee that it will work."),
        ]),
        (tr("Tempo and drums"), [
            tr("After the first recording the program suggests the tempo and the meter. It is a suggestion: clear rhythm works well, sparse or very "
               "muted playing can fool it. The drums follow every change you make."),
            "- " + tr("<b>Wrong tempo:</b> type the number, press \u00f72 or \u00d72, or press <b>Tap</b> (or <b>T</b>) in time."),
            "- " + tr("<b>The kick is on the wrong beat:</b> the Beat 1 arrows move the drums beat by beat."),
            "- " + tr("<b>Room</b> on the drum track: 0 is dry, more puts them in a room (reverb, dry/wet)."),
            "- " + tr("<b>Drums only somewhere:</b> drag over the part you want, then Edit &gt; Drums in the selected part, or No drums in the selected part."),
            "- " + tr("<b>Drums first:</b> in an empty jam set the tempo, the meter and the number of bars, press Add drums and record along."),
            "## " + tr("A verse and a chorus with a different tempo"),
            tr("Click where the chorus starts and press <b>+</b> beside Section, then set its tempo and meter. If you select a part first, only that part "
               "becomes a section and the old tempo comes back after it. A gradual change of tempo is not possible, only from section to section."),
        ]),
        (tr("Tracks and mix"), [
            "- " + tr("<b>Level:</b> 100% (0 dB) is what the program chose for that recording, 50% sounds half as loud, 200% twice as loud. "
                      "You can type an exact value. A double click on the slider or knob brings it back."),
            "- " + tr("<b>Pan</b> (the place in the stereo picture, left - right): from L 100 to R 100, 0 is the middle. Two guitars usually sound wider when they are apart, for example L 70 and R 70."),
            "- " + tr("<b>S</b> is solo: only that track is heard. The export stays the same. The loudspeaker mutes a track, in the export too."),
            "- " + tr("<b>Several tracks together:</b> Ctrl + click or Shift + click on their names. One change then works on all of them. Esc lets go."),
            "- " + tr("<b>Whole mix</b>, at the bottom, shows the level of everything together."),
            "- " + tr("<b>Edit &gt; Make the tracks equally loud, without clipping</b> measures how loud each track really sounds, evens them out and leaves enough room so the mix does not clip."),
            "- " + tr("<b>A reference track</b> (Jam menu) is a song you compare with or practise to. You hear it, but it never gets into the export or the measurements."),
        ]),
        (tr("Editing"), [
            tr("The recordings themselves are never changed. A cut only remembers what plays where, so <b>Undo</b> (Ctrl+Z) brings everything back."),
            "- " + tr("<b>Move:</b> hold a recording by the strip at its top. It catches on the other recordings, the cursor and the beat. Hold Shift to move it freely."),
            "- " + tr("<b>Select a part:</b> drag over the waveform. Then drag it, copy it (Ctrl+C, Ctrl+V) or delete it (Delete). Deleting leaves silence, nothing slides over."),
            "- " + tr("<b>Split:</b> press <b>S</b> at the cursor. A double click selects one piece."),
            "- " + tr("<b>Loop:</b> press <b>L</b> to repeat the selected part, or the whole section."),
            "- " + tr("<b>Bookmark:</b> press <b>B</b> while you listen or record. Click the flag to go back there."),
            "- " + tr("<b>Zoom:</b> Ctrl + mouse wheel. Shift + mouse wheel moves along the jam."),
            "## " + tr("Bookmarks, notes and tags"),
            tr("These are for you, so that tomorrow you still know what you meant today. They change nothing in the sound."),
            "- " + tr("<b>A bookmark</b> marks a moment: the best riff, a mistake to repair, the place where a solo could start. Put it with <b>B</b> or Edit &gt; Bookmark here, "
                      "anywhere in the jam, while you record, listen or stand still. It lands at the cursor."),
            "- " + tr("<b>A comment on a bookmark:</b> right-click its flag, Rename, and write a few words instead of the number, for example \u201cguitar late here\u201d."),
            "- " + tr("<b>Notes</b> (Jam menu) belong to the whole jam: the tuning, the preset, the pickup, the words, what to do next. Write them right after recording, while you still remember."),
            "- " + tr("<b>Tags and status</b> (Jam menu) are for finding a jam among many: short words, for example \u201criff, slow\u201d, and whether it is an idea, in progress or finished. "
                      "You see them beside the name and under Recent jams."),
            "- " + tr("<b>Bookmark or section?</b> A bookmark only marks a place. A section also has its own tempo and meter."),
            tr("In an export all of this is in the file <b>notes.txt</b>, and the bookmarks are also in the REAPER or Ardour project."),
        ]),
        (tr("Analysis"), [
            tr("The reports are made by fixed rules on this computer, without AI. They say what the numbers suggest; your ears decide."),
            "- " + tr("<b>Compare two tracks:</b> which one is louder, whether they sit in the same place, and in which range they cover each other."),
            "- " + tr("<b>Check sound:</b> whether the mix is boomy, muddy, harsh or thin, and which track causes it."),
            "- " + tr("<b>Key and chords:</b> a question mark means that the program is not sure. E5 is a power chord, neither major nor minor."),
            "- " + tr("<b>Tablature:</b> single notes on a clean guitar work best. Chords are only a sketch, because the program hears which chord it is, not how you hold it."),
            tr("<b>Explain</b> copies a question with the measured numbers. Paste it into any AI chat you use. Only text is copied, never the recording."),
        ]),
        (tr("Export and sharing"), [
            "- " + tr("<b>WAV</b> is full quality, <b>FLAC</b> the same in a smaller file, <b>MP3</b> small, for a phone or a message."),
            "- " + tr("<b>Every track separately</b> gives files of equal length that start together, so they fit in any studio program. Drums also come as MIDI, with the tempo map."),
            "- " + tr("<b>REAPER or Ardour project:</b> a folder with a project you simply open there. Every track keeps its recording without changes, its parts, level and pan. Sections and bookmarks come too."),
            "## " + tr("To a folder or as a ZIP file"),
            "- " + tr("<b>Export to a folder</b> (the Export button) makes a new folder with the date, inside the jam's <b>export</b> folder: the mix, the tracks, "
                      "the drums as MIDI, the notes and, if you want, a project for REAPER or Ardour and the deleted recordings (in the folder <b>removed</b>). Nothing is overwritten."),
            "- " + tr("<b>Export as a ZIP file</b> (Jam menu) puts the mix, the tracks, the MIDI and the notes into one file, to send or to keep, together with the recordings as they were made. "
                      "Deleted recordings and the REAPER and Ardour projects are not in it."),
            "- " + tr("<b>Import a jam from a ZIP file</b> (Jam menu) opens such a file as an ordinary jam, also one from an older version."),
        ]),
        (tr("AI connection"), [
            tr("The program works completely without AI. If you use one, there are two ways. In both you sign in only in your own AI app; "
               "this program never asks for a password or a key."),
            "## " + tr("The simple way: Explain"),
            tr("Every report has the button <b>Explain</b>. It copies a ready question with the measurements. Paste it into the AI chat you use."),
            "## " + tr("The full way: MCP"),
            tr("MCP is a common way for AI apps to talk to programs. The AI app then sees the open jam: tracks, levels, tempo, the cursor and the "
               "selected part. It can check the bass and treble, compare two tracks and name the key and chords."),
            "- " + tr("Open <b>Options &gt; Connection with an AI app (MCP)</b> and tick the box."),
            "- " + tr("<b>Claude Desktop:</b> in this program press <b>Copy for Claude Desktop</b>. In Claude open Settings &gt; Developer &gt; Edit Config, "
                      "open the file it shows and paste the text. If the file already has other servers, add only the guitar-sketchpad part. "
                      "Save, quit Claude completely and start it again."),
            "- " + tr("<b>Claude Code:</b> press <b>Copy for Claude Code</b> and paste the command into a terminal."),
            "- " + tr("<b>Another app:</b> look for <b>MCP servers</b> in its settings and add a local (stdio) server. The command and its arguments are written in the same window."),
            "- " + tr("Keep Guitar SketchPad open and ask, for example: <i>Look at my jam. Do the two guitars get in each other's way?</i>"),
            tr("The AI can also <b>propose</b> even levels or lining up two recordings. A question then opens in this program; nothing happens until you agree, and Undo works."),
            tr("It cannot record, delete or open files, and it never gets the recording. The connection works only on this computer. What the AI reads goes to its own service, like anything you type there."),
            tr("If it does not work: the program has to be open with the box ticked, and after moving the program to another folder the settings have to be copied again."),
            "## " + tr("AI on your own computer"),
            tr("A local AI works too, also without a graphics card, only more slowly. One tried combination is AnythingLLM with Ollama (model qwen2.5:3b) "
               "and LanceDB, all on the processor. With small models Explain is the more reliable way: they often use MCP tools clumsily."),
        ]),
        (tr("Voice commands (experimental)"), [
            tr("When your hands are on the guitar, you can say a short English word: <b>play, stop, record, save that, from the start, loop, bookmark, undo</b>."),
            "- " + tr("Turn it on in <b>Options &gt; Voice commands</b>. If the package does not hold what is needed, it is downloaded once, about {mb} MB.", mb=104),
            "- " + tr("It needs its own microphone near you, not the guitar input."),
            "- " + tr("Say the word on its own, with a short silence before and after it."),
            tr("This is experimental: some words will not be understood the first time. Speech is recognised on this computer and is not sent anywhere."),
        ]),
        (tr("Keyboard shortcuts"), [
            "- " + tr("<b>Space</b>: play and stop"), "- " + tr("<b>Ctrl+R</b>: record and stop"), "- " + tr("<b>Home</b>: back to the start"),
            "- " + tr("<b>K</b>: the last 60 seconds become a track"), "- " + tr("<b>T</b>: tap the tempo"), "- " + tr("<b>B</b>: bookmark"),
            "- " + tr("<b>L</b>: loop"), "- " + tr("<b>S</b>: split at the cursor"), "- " + tr("<b>Delete</b>: delete the selected part"),
            "- " + tr("<b>Ctrl+C, Ctrl+X, Ctrl+V</b>: copy, cut and paste a part"), "- " + tr("<b>Ctrl+Z, Ctrl+Shift+Z</b>: undo and redo"),
            "- " + tr("<b>Ctrl+E</b>: export"), "- " + tr("<b>Ctrl +, Ctrl \u2212, Ctrl+0</b>: zoom in, zoom out, whole jam"), "- " + tr("<b>F1</b>: this help"),
        ]),
        (tr("When something is wrong"), [
            "- " + tr("<b>The level does not move:</b> wrong card or wrong input. Options &gt; Audio device, press <b>Look again</b> if you have just plugged the card in, and try input 2."),
            "- " + tr("<b>Windows: the card is plugged in but not in the list.</b> Windows has probably set it to a sound format it does not accept. "
                      "Options &gt; Audio device then says which card it is and what to do: choose another format in Windows, 48000 Hz or 44100 Hz, "
                      "whichever the card takes. The program works with both."),
            "- " + tr("<b>Nothing is heard:</b> the sound comes from the same card you record with. Plug the headphones in there."),
            "- " + tr("<b>The recording clips</b> (the red light at the input meter): lower the gain on the card or the output of the pedal. A clipped recording cannot be repaired later."),
            "- " + tr("<b>Crackling or gaps:</b> close other programs, turn off voice commands and the last 60 seconds in Options."),
            "- " + tr("<b>The device cannot be opened:</b> another program is probably using it. Close that program and try again."),
            "- " + tr("<b>The drums run away from the guitar:</b> the tempo is close but not exact, or the playing changes speed. Type the tempo with a decimal, or start a new section where it changes."),
            "- " + tr("<b>A deleted track:</b> Undo, or look in the jam's <b>removed</b> folder."),
            tr("If the program does not open at all, the reason is in <b>settings/last-run.log</b> in the program's folder. Audio errors are written there too."),
        ]),
        (tr("Typed commands"), [
            tr("Everything important also works without the window, for people who like a terminal. The commands are in English."),
            "- " + tr("Linux: <b>./start.sh --terminal</b> in the program's folder. Windows: <b>Guitar SketchPad Terminal</b> in the program's folder."),
            "- " + tr("<b>sp help</b> lists the commands, for example <b>sp record</b>, <b>sp drums</b>, <b>sp export --reaper</b>."),
            tr("What the commands call a project is a jam here. Both open the same folders, only not at the same time."),
        ]),
    ]


def page(title: str, parts: list[str]) -> str:
    out, inside = [f"<h2>{title}</h2>"], False
    for p in parts:
        if p.startswith("- ") != inside:
            inside = not inside
            out.append("<ul>" if inside else "</ul>")
        if inside:
            out.append(f"<li style='margin-bottom: 7px'>{p[2:]}</li>")
        else:
            out.append(f"<h3>{p[3:]}</h3>" if p.startswith("## ") else f"<p>{p}</p>")
    return "".join(out) + ("</ul>" if inside else "")


def manual() -> Path:
    """The same text as a PDF with pictures, made by packaging/manual/make_pdf.py."""
    return APP / f"docs/Guitar-SketchPad-manual-{'sr' if language().startswith('sr') else 'en'}.pdf"


class HelpDialog(QDialog):
    """Not modal: it can stay open beside the work."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(tr("Help"))
        room = self.screen().availableGeometry()
        self.resize(min(960, room.width() - 60), min(700, room.height() - 60))
        self.pages, self.list, self.text = topics(), QListWidget(), QTextBrowser()
        self.list.addItems([t.split(" (")[0] for t, _ in self.pages])
        self.list.setFixedWidth(self.list.sizeHintForColumn(0) + 44)
        self.text.document().setDocumentMargin(16)
        self.text.document().setIndentWidth(24)
        self.list.currentRowChanged.connect(lambda i: self.text.setHtml(page(*self.pages[i])))
        self.list.setCurrentRow(0)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.close)
        close.setAutoDefault(False)
        self.pdf = QPushButton(tr("Open as PDF, with pictures"))
        self.pdf.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(manual()))))
        self.pdf.setAutoDefault(False), self.pdf.setVisible(manual().exists())
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.list), row.addWidget(self.text, 1)
        below = QHBoxLayout()
        below.addWidget(self.pdf), below.addStretch(), below.addWidget(close)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 16, 16, 14), box.setSpacing(12)
        box.addLayout(row, 1), box.addLayout(below)


class AboutDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("About"))
        picture = QLabel()
        picture.setPixmap(theme.app_icon().pixmap(112, 112))
        name = QLabel(f"Guitar SketchPad {VERSION_NAME}")
        name.setStyleSheet("font-size: 22px; font-weight: 600;")
        text = QLabel(tr("Record a guitar idea, get drums that follow it.") + "<br><br>\u00a9 2026 " + tr("Bojan Bogdanović") + "<br><br>"
                      + tr("Free software under the GNU General Public License, version 3. You may use it, study it, change it and pass it on; "
                           "whoever passes it on has to give the same freedom to others.") + "<br><br>"
                      + tr("It comes without any warranty."))
        text.setWordWrap(True), text.setFixedWidth(430)
        text.setMinimumHeight(text.heightForWidth(430))
        licence, libs, close = QPushButton(tr("Licence")), QPushButton(tr("Libraries used")), QPushButton(tr("Close"))
        licence.clicked.connect(self._licence), libs.clicked.connect(self._libraries), close.clicked.connect(self.accept)
        licence.setAutoDefault(False), libs.setAutoDefault(False)
        words = QVBoxLayout()
        words.addWidget(name), words.addSpacing(6), words.addWidget(text), words.addStretch()
        top = QHBoxLayout()
        top.setSpacing(22)
        top.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop), top.addLayout(words)
        row = QHBoxLayout()
        row.addWidget(licence), row.addWidget(libs), row.addStretch(), row.addWidget(close)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 18), box.setSpacing(18)
        box.addLayout(top), box.addLayout(row)
        box.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)

    def _licence(self) -> None:
        try:
            text = (APP / "LICENSE").read_text(encoding="utf-8")
        except OSError:
            QDesktopServices.openUrl(QUrl("https://www.gnu.org/licenses/gpl-3.0.html"))
            return
        self._show(tr("Licence"), text, True)

    def _libraries(self) -> None:
        lines = "\n".join(f"{a}: {b}" for a, b in LIBRARIES)
        self._show(tr("Libraries used"), tr("Guitar SketchPad is built with the work of others. Thank you!") + "\n\n" + lines + "\n\n"
                   + tr("The full texts are in the folders licenses and libs, beside the program."), False)

    def _show(self, title: str, text: str, wide: bool) -> None:
        d = QDialog(self)
        d.setWindowTitle(title)
        view = QPlainTextEdit(text)
        view.setReadOnly(True)
        if wide:
            view.setStyleSheet("font-family: monospace; font-size: 13px;")
        close = QPushButton(tr("Close"))
        close.clicked.connect(d.accept)
        box = QVBoxLayout(d)
        box.addWidget(view, 1), box.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        d.resize(700 if wide else 520, 600 if wide else 420)
        d.exec()

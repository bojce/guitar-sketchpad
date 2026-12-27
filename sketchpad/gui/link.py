# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Bojan Bogdanović
"""The window's end of the MCP connection (see ../mcp.py): answers questions about the open jam and
shows proposals. Off until the player turns it on; closed together with the window."""
from __future__ import annotations

import html
import json
import shlex
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from .. import compare, facts, harmony, mixer, tone
from ..i18n import tr
from ..mcp import MOST, TOOLS, WAIT, address
from ..place import mcp_command
from .dialogs import AlignDialog, in_background

COMMAND, ARGS = mcp_command()


class Answer(Exception):
    """A problem to tell the AI app in plain words."""


class Link(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.server: QLocalServer | None = None

    @property
    def on(self) -> bool:
        return self.server is not None

    def start(self) -> None:
        self.stop()
        path = address()
        if sys.platform != "win32":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        s = QLocalServer(self)
        s.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(path)              # left behind by a crash; only one window can be open
        if not s.listen(path):
            raise OSError(s.errorString())
        s.newConnection.connect(self._called)
        self.server = s

    def stop(self) -> None:
        s, self.server = self.server, None
        if s is not None:
            s.close()
            s.deleteLater()

    # ---- one question, one answer --------------------------------------------------
    def _called(self) -> None:
        while self.server and (sock := self.server.nextPendingConnection()):
            sock.disconnected.connect(sock.deleteLater)
            sock.readyRead.connect(lambda s=sock: self._read(s))
            if sock.bytesAvailable():
                self._read(sock)

    def _read(self, sock) -> None:
        if not sock.canReadLine():
            if sock.bytesAvailable() > MOST:
                sock.abort()
            return
        line, done = bytes(sock.readLine().data()), [False]

        def reply(ok: bool, text: str) -> None:
            if done[0]:
                return
            done[0] = True
            try:
                sock.write(json.dumps({"ok": ok, "text": text}, ensure_ascii=False).encode() + b"\n")
                sock.flush()
                sock.disconnectFromServer()
            except RuntimeError:                          # the AI app did not wait
                pass
        try:
            d = json.loads(line)
            names = {t["name"] for t in TOOLS}
            if d["tool"] not in names or not isinstance(d["args"], dict):
                raise Answer("This cannot be done from here.")
            getattr(self, d["tool"])(reply, **{k: str(v) for k, v in d["args"].items()})
        except Answer as e:
            reply(False, str(e))
        except (ValueError, KeyError, TypeError) as e:
            reply(False, f"The question was not understood: {e}")
        except Exception as e:
            reply(False, str(e))

    # ---- helpers ----
    def _track(self, name: str):
        ts = self.w.project.tracks
        t = next((t for t in ts if t.name.lower() == name.strip().lower()), None)
        if t is None and name.strip().isdigit() and 1 <= int(name) <= len(ts):
            t = ts[int(name) - 1]
        if t is None:
            raise Answer(f"There is no track \"{name}\". Tracks: " + (", ".join(x.name for x in ts) or "none"))
        return t

    def _part(self, name: str):
        if not name:
            return None, None
        p, secs = self.w.project, self.w.project.sorted_sections()
        for i, s in enumerate(secs):
            if s.name.lower() == name.strip().lower():
                return s.start, secs[i + 1].start if i + 1 < len(secs) else p.length()
        raise Answer(f"There is no section \"{name}\". Sections: " + (", ".join(s.name for s in secs) or "none"))

    def _measure(self, reply, work) -> None:
        if not self.w.project.tracks:
            raise Answer("The jam is empty: nothing has been recorded yet.")
        if self.w.engine.state == "record":
            raise Answer("The player is recording right now. Try again when the recording has stopped.")
        in_background(self, work, lambda text, err: reply(err is None, text if err is None else str(err)))

    def _tell(self, what: str) -> None:
        if self.w.engine.state != "record" and not self.w.busy:
            self.w.say(tr("The AI app looked at: {what}.", what=what))

    # ---- what can be asked (names as in mcp.TOOLS) -------------------------------------
    def get_jam(self, reply) -> None:
        w, p = self.w, self.w.project

        def work():
            return facts.jam(p, measure=w.engine.state != "record")

        def done(d, err):
            if err is not None:
                return reply(False, str(err))
            for t, x in zip(p.tracks, d["tracks"]):
                x["solo"], x["selected"] = t.file in w.soloed, t.file in w.picked
            s = w.current_section()
            d["program"] = {"state": {"idle": "stopped", "play": "playing", "record": "recording"}.get(w.engine.state, "stopped"),
                            "cursor_s": round(w.tl.cursor, 2), "section_at_cursor": s.name if s else None,
                            "selected_part": {"track": w.sel[0].name, "from_s": round(w.sel[1], 2), "to_s": round(w.sel[2], 2)}
                            if w.sel else None, "loop_s": [round(x, 2) for x in w.tl.loop] if w.tl.loop else None}
            reply(True, facts.as_json(d))
            self._tell(tr("the open jam"))
        in_background(self, work, done)

    def check_sound(self, reply, track: str = "", section: str = "") -> None:
        p, part = self.w.project, self._part(section)
        name = self._track(track).name if track else None
        self._measure(reply, lambda: tone.report(tone.check(p, name, *part)))
        self._tell(tr("Check sound"))

    def compare_tracks(self, reply, track_a: str, track_b: str, section: str = "") -> None:
        p, a, b, part = self.w.project, self._track(track_a), self._track(track_b), self._part(section)
        if a is b:
            raise Answer("These are the same track. Choose two different ones.")
        self._measure(reply, lambda: compare.full_report(compare.compare(p, a, b, *part)))
        self._tell(tr("Compare two tracks"))

    def key_and_chords(self, reply, track: str = "", section: str = "") -> None:
        p, one, part = self.w.project, self._track(track) if track else None, self._part(section)
        self._measure(reply, lambda: harmony.report(p, harmony.find(p, [one] if one else None, *part)))
        self._tell(tr("Key and chords"))

    # ---- proposals: the player decides in the window --------------------------------------
    def _free(self) -> None:
        if not self.w.project.takes():
            raise Answer("There is no recording in this jam yet.")
        if self.w.engine.state == "record" or self.w.busy or QApplication.activeModalWidget() is not None:
            raise Answer("The player is busy with something else in the program right now. Try again a little later.")

    def _show(self, dialog: QDialog, reply, accepted) -> None:
        """Asks without stopping the window; the AI app hears the decision."""
        p = self.w.project

        def closed(r) -> None:
            if r and self.w.project is p:
                text = accepted()
                reply(True, text)
            else:
                reply(True, "The player decided against it. Nothing was changed.")
            dialog.deleteLater()
        dialog.finished.connect(closed)
        QTimer.singleShot(int((WAIT - 10) * 1000), dialog, lambda: reply(
            True, "The player has not decided yet; the question is still open in the program. Call get_jam later to see what happened."))
        dialog.open()
        dialog.raise_(), dialog.activateWindow()
        QApplication.alert(self.w)

    def propose_even_levels(self, reply) -> None:
        self._free()
        w, p = self.w, self.w.project
        lines = []
        for t in p.tracks:
            g = mixer.auto_gain(p, t)
            if g is not None and abs(g - t.gain_db) >= 0.5:
                much = w._much(g - t.gain_db)
                lines.append(tr("{name}: {much} louder", name=t.name, much=much) if g > t.gain_db else
                             tr("{name}: {much} quieter", name=t.name, much=much))
        if not lines:
            return reply(True, "The tracks already sound equally loud, so nothing was proposed.")
        box = QDialog(w)
        box.setWindowTitle(tr("A proposal from the AI app"))
        text = QLabel(tr("The AI app proposes to make the tracks equally loud:") + "\n\n" + "\n".join(lines) + "\n\n"
                      + tr("If needed, the whole mix is turned down so that it does not clip. Undo brings the old levels back."))
        text.setWordWrap(True), text.setTextFormat(Qt.TextFormat.PlainText)
        self._buttons(box, text, tr("Do it"))

        def accepted() -> str:
            w.stop()
            w.level_all()
            return "The player agreed and it is done. The program says: " + w.status.text()
        self._show(box, reply, accepted)

    def propose_alignment(self, reply, stays: str, moves: str) -> None:
        self._free()
        w, a, b = self.w, self._track(stays), self._track(moves)
        if b.kind != "audio":
            raise Answer("Drums made by the program follow the tempo and cannot be moved. Let the recording move instead.")
        if a is b:
            raise Answer("These are the same track. Choose two different ones.")
        w.stop()
        w._flush()
        d = AlignDialog(w, w.project, w.engine, w.cfg)
        d.choose(a, b)
        d.setWindowTitle(tr("A proposal from the AI app") + ": " + tr("Align two recordings"))
        d.finished.connect(lambda _: w._load_voices())

        def accepted() -> str:
            ms = d.shift() * 1000
            if not ms:
                return "The player agreed, but there was nothing to move."
            w.shift_track(d.moving(), d.shift(), d.part())
            return f"The player agreed. {d.moving().name} was moved by {ms:+.1f} ms (minus = earlier)."
        self._show(d, reply, accepted)

    @staticmethod
    def _buttons(box: QDialog, text: QLabel, yes: str) -> None:
        ok, no = QPushButton(yes), QPushButton(tr("Cancel"))
        no.setDefault(True)                                # nothing happens by pressing Enter by accident
        ok.setAutoDefault(False)
        ok.clicked.connect(box.accept), no.clicked.connect(box.reject)
        row = QHBoxLayout()
        row.addStretch(), row.addWidget(no), row.addWidget(ok)
        col = QVBoxLayout(box)
        col.setContentsMargins(20, 20, 20, 16), col.setSpacing(16)
        col.addWidget(text), col.addLayout(row)
        box.setMinimumWidth(460)


def config_text() -> str:
    return json.dumps({"mcpServers": {"guitar-sketchpad": {"command": COMMAND, "args": ARGS}}}, indent=2, ensure_ascii=False)


def command_text() -> str:
    words = [COMMAND, *ARGS]
    return "claude mcp add --scope user guitar-sketchpad -- " + (subprocess.list2cmdline(words) if sys.platform == "win32" else shlex.join(words))


class LinkDialog(QDialog):
    def __init__(self, parent, link: Link, cfg: dict):
        super().__init__(parent)
        self.link, self.cfg = link, cfg
        self.setWindowTitle(tr("Connection with an AI app (MCP)"))
        intro = QLabel(tr("Your own AI app on this computer can see the open jam: tracks, levels, tempo, cursor and what you just changed. It can "
                          "check the bass and treble, compare two tracks and name the key and the chords. It can propose even levels or "
                          "lining up two recordings, but you decide here, and Undo works. It cannot record, delete or open files, and it "
                          "never gets the recording itself."))
        self.on = QCheckBox(tr("Let an AI app on this computer see the open jam"))
        self.on.setChecked(link.on)
        self.on.toggled.connect(self._toggle)
        steps = QLabel(tr("<b>Set it up once</b><br><br>"
                          "<b>Claude Desktop:</b> Settings, Developer, Edit Config. Paste the text from the first button into that file (if the "
                          "file already has \"mcpServers\", add only the \"guitar-sketchpad\" part). Save it, quit Claude completely and "
                          "start it again.<br><br>"
                          "<b>Claude Code:</b> paste the command from the second button into a terminal.<br><br>"
                          "<b>Another app with MCP:</b> add a local (stdio) server with the command {command} and the arguments {args}.<br><br>"
                          "Then keep this program open and ask, for example: <i>Look at my jam in Guitar SketchPad. Do the guitars get in each "
                          "other's way?</i><br><br>"
                          "You sign in only in your AI app. This program never asks for a password or a key. What the AI app reads goes to "
                          "its own service, like anything else you type there.", command=f"<b>{html.escape(COMMAND)}</b>", args=f"<b>{html.escape(chr(32).join(ARGS))}</b>"))
        steps.setTextFormat(Qt.TextFormat.RichText)
        for lab in (intro, steps):
            lab.setWordWrap(True), lab.setFixedWidth(640)
            lab.setMinimumHeight(lab.heightForWidth(640))

        steps.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.note = QLabel()
        self.note.setObjectName("dim"), self.note.setWordWrap(True)
        a, b, close = QPushButton(tr("Copy for Claude Desktop")), QPushButton(tr("Copy for Claude Code")), QPushButton(tr("Close"))
        a.clicked.connect(lambda: self._copy(config_text())), b.clicked.connect(lambda: self._copy(command_text()))
        close.clicked.connect(self.accept)
        for x in (a, b, close):
            x.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(a), row.addWidget(b), row.addStretch(), row.addWidget(close)
        col = QVBoxLayout(self)
        col.setContentsMargins(20, 20, 20, 16), col.setSpacing(14)
        for w in (intro, self.on, steps, self.note):
            col.addWidget(w)
        col.addLayout(row)

    def _copy(self, text: str) -> None:
        QApplication.clipboard().setText(text)
        self.note.setText(tr("Copied."))

    def _toggle(self, on: bool) -> None:
        self.note.clear()
        if on:
            try:
                self.link.start()
            except OSError as e:
                QMessageBox.warning(self, self.windowTitle(), str(e))
                self.on.setChecked(False)
                return
        else:
            self.link.stop()
        self.cfg["ai"] = on

# Guitar SketchPad

> Some of you will remember when garage rehearsals were recorded on a cassette recorder. Well, this is a modern one, with a few more options.
>
> I am not a professional musician, but I have played the guitar for years, and between simple audio recorders and heavy DAWs I never found
> anything made for the moment when a good riff pops out while you practise. So this program came about: record the idea, add a second guitar, a
> bass and drums that follow you, place them in the stereo field, and hear what it really sounds like. It is meant to stay quick and light, and not to become
> yet another "Lite DAW".
>
> Bojan Bogdanović. [The whole story](docs/STORY.md) ([на српском](docs/STORY.sr.md))

Record a guitar idea freely, get a drum track that follows it, stack a second guitar and a bass, export.
Not a DAW: it is the notebook you reach for before one.

![The window in the retro look](docs/window.png)

- No click and no setup: play, and the program finds the tempo and the meter
- Drums follow every section, also when the tempo and the meter change
- The last 60 seconds are always kept, for the riff nobody recorded
- Export to WAV, FLAC, MP3, drum MIDI, or straight to a REAPER or an Ardour project
- Key, chords, a simple tab and plain-language sound reports, all computed on your computer
- English and Serbian (Cyrillic and Latin); a retro mixing desk or a plain modern look, each light or dark

Free software: GPL v3, (C) 2026 Bojan Bogdanović.

## Install and start

Everything is on the **Releases** page. No administrator password is asked for.

| System | File | For whom |
|---|---|---|
| Windows 10 (1809 or newer) and 11, 64-bit | `..._Win64.exe` | An ordinary installer with everything inside |
| Linux, 64-bit | `..._Linux_x64_Full.tar.xz` | **Recommended.** Everything inside, needs no internet |
| Linux, 64-bit | `..._Linux_x64_Small.tar.xz` | A smaller download; fetches the sound and analysis libraries on the first run (about 80 MB), and the voice model only if you turn voice commands on |
| Linux | `..._Linux_CLI.tar.xz` | Typed commands only, no window. Uses your system's Python (3.10 or newer) |
| macOS 14 or newer, Apple silicon | `...-experimental_macOS_arm64.dmg` | **Experimental**, see below |

**Windows:** start the `.exe`. The program is not signed with a paid certificate, so Windows may show a blue warning: *More info*,
*Run anyway*. A newer version is installed over the old one and keeps the settings. Remove it in Settings > Apps.

If the card is plugged in but not in the list, Windows has probably set it to a sound format it does not accept.
Options > Audio device says which card it is and what to do.

**Linux** (about Ubuntu 22.04 or newer): unpack the file and run `start.sh` (double click and *Run as a Program*, or in a terminal).
The first run asks where the program should live:

- *Install it for me*: `~/.local/share/guitar-sketchpad`, or a folder you choose, with a shortcut in the menu and on the
  desktop if you like. The unpacked folder can be deleted afterwards. A newer version installed over it keeps the settings.
- *Leave it in this folder*: portable, for example on a USB stick.

To remove an installed copy, right click on the program's icon, or `start.sh --uninstall`.

Jams always stay where they are.

### macOS: help wanted

The macOS version is **experimental**. Automatic tests run on a Mac in GitHub's data centre, which has no sound card, so
**nobody has tried recording and listening with a real one yet**. If you do, please tell us how it went, also when everything works.

1. Open the `.dmg` and drag **Guitar SketchPad** onto **Applications**.
2. Open it from Applications. It is not signed with a paid Apple certificate, so macOS says that it cannot check it. Choose *Done*.
3. Open System Settings > Privacy & Security, scroll down to Security, choose *Open Anyway* and type your password. This is needed
   only once. The button is there for about an hour after you tried to open the program.
4. Allow the microphone when macOS asks. That is what it calls every sound input, your sound card too.

Then [tell us](../../issues/new?template=macos.md): which Mac, which version of macOS, which sound card, and what happened.

To remove it, drag the program to the Trash. Voice commands download their model on first use, about 104 MB.

### From the source code

On Linux, `./start.sh` in this folder. The first start puts the Python libraries into
`.venv/` here (about 550 MB on disk); if a system package is missing it asks before installing it with
`sudo apt-get`. `./start.sh --remove-shortcut` removes the menu shortcut before you delete the folder.

## When something does not work

On Linux, Windows or macOS, please [report it](../../issues/new?template=report.md): your system, your sound card, what you did
and what happened. Attach `last-run.log` if you can; when the program does not open, the reason is in it:

- Linux: `~/.local/share/guitar-sketchpad/settings/` (or `settings/` in the folder it runs from)
- Windows: `%LOCALAPPDATA%\Programs\Guitar SketchPad\settings\`
- macOS: `~/Library/Application Support/Guitar SketchPad/`

Audio errors are written there too. **Help** (F1) in the program explains
everything in more detail than this page; the same text with pictures is in
[docs/Guitar-SketchPad-manual-en.pdf](docs/Guitar-SketchPad-manual-en.pdf).

## Using the window

1. **Options > Audio device**: choose your interface and play; the level should move.
2. **Record**, play, **Stop**. No click. The program suggests the tempo.
3. **Add drums**. Wrong tempo: type it, or use /2 and x2. Kick on the wrong beat: the
   Beat 1 arrows. The drums follow every change.
4. **Record** again for the second guitar or the bass. Click in the recording first to
   start from that point. Mono or Stereo is the switch next to the instrument.
5. Level and pan: slider, or type an exact value (`80`, `L70`, `R70`, `0`). Double-click
   a slider to reset it. Level is shown in % or dB (**Options > Show levels in**):
   100 % (0 dB) is the level the program chooses for a new track, 50 % sounds half as
   loud (-10 dB), 200 % twice as loud (+10 dB). A new track starts in the middle.
   The drums also have **Room**: 0 is dry, for clean guitars; more suits effects.
6. **Edit** (see below): split, move, copy or delete parts. **Undo** brings everything back.
7. **Compare** and **Check sound** open a report with a chart; it can be saved to the
   jam's `analysis/` folder. The **Analysis** menu also has the key, the chords and a tab.
8. **Export** writes the mix (WAV, FLAC or MP3, or more than one), if you like every track
   separately, `drums.mid` and notes to a new folder in the jam's `export/`. If you like, the deleted recordings
   go along (in `removed/`). It can also make a **REAPER** or an
   **Ardour** project: every track with its own recording, parts, level and pan, the tempo map, sections and bookmarks.

**Instruments:** Guitar and Bass are one click beside Record; the third button, **More**, holds acoustic
guitar, vocal, keys, drums and other. Click the picture on a track to change it later.

**Several tracks at once:** Ctrl + click on a track's name adds it, Shift + click takes everything
in between, Esc lets go. Level, mute, solo, moving and Delete then work on all of them, and one
Undo brings everything back.

**Reference track:** Jam > Add a reference track, or the menu on a track. You hear it, but it is
not in the export, the sound check, or the key and chords.

**One file for the whole jam:** Jam > Export as a ZIP file holds the recordings, the mix, every track, the drums as MIDI
and the notes, without deleted recordings and without REAPER and Ardour projects. Jam > Import a jam from a ZIP file opens it again.

**Key, chords and tab** (Analysis menu): the program says when it is not sure (a name with `?`). Two
notes without a third are a power chord (E5), neither major nor minor. The tab follows single notes one
by one; chords in it are only a sketch, because the program hears which chord it is, not how it was held.
A clean recording of one guitar gives the best result.

**Several inputs at once** (experimental: tried only with a virtual 8-channel card, never with a real one, so it may not work with yours): Options > Audio
device, choose the card by its own name, then *Record several inputs at once*. Every input, or a stereo
pair, becomes its own track. The button **Several** beside Mono and Stereo switches it on and off.
If only the first two inputs of a card are heard through "pipewire", choose the card by its own name instead.

**Moving a recording:** hold it by the strip at its top and drag. It catches on the start, the end
and the first sound of the other recordings, on the cursor and on the beat; a green line over
all tracks shows where. Hold Shift to move it freely. A recording that was split has a strip
on every piece.

**Editing parts:** drag over a recording to select a part, or press **S** to split at the
cursor and double-click a part to select it. Drag the selection to move it, Ctrl+C and
Ctrl+V to copy it to the cursor, Delete to leave silence there. Starts and ends snap to a near
beat. The same is under the right mouse button. The recordings themselves are never
changed: a jam only remembers which piece plays where. **Undo** (Ctrl+Z) and **Redo**
(Ctrl+Shift+Z) cover everything you hear: takes, removed tracks, cuts, levels, tempo,
sections, drums and bookmarks, until you open another jam or close the program.

**The last 60 seconds:** the button **Keep** beside Record turns this on and off. The program always holds the last
minute of what you play (in memory only, nothing is written). When something good happened,
click **To track**, the arrow beside the counter, or press **K**, and it becomes a track.
If the jam was playing, the take lands exactly where you played it; otherwise it goes to the
cursor, without the silence around it. Options > Keep the last 60 seconds does the same as the button.

**Edit > Make the tracks equally loud, without clipping** measures how loud every track really sounds
(LUFS, pauses do not count), evens them out and, if the whole mix would clip, turns it down. What
changed is written at the bottom of the window. A recording that clipped while it was being
recorded cannot be repaired this way; the program tells you where it happened.
**Edit > Align two recordings** finds how many milliseconds one recording is late or early
against another (or against the drums), lets you hear both, and moves it when you confirm. With a
part selected, only that part moves. Both can be undone.

**Zoom:** Ctrl + mouse wheel, the buttons above the tracks or the View menu. The bar under the
tracks moves along the jam (also Shift + mouse wheel), the one on the right goes up and
down the tracks.

**Loop:** press **L** or the loop button to repeat the selected part, or the section at the
cursor when nothing is selected. Selecting another part moves the loop there.

**Drums with gaps:** select a part and use the right mouse button (or Edit): *Drums in the
selected part*, *No drums in the selected part*. If there are no drums yet, **Add drums** makes
them only in the selected part. The edges go to whole bars, and the gaps stay when the tempo
changes. **+** next to Section turns the selected part into a section with its own tempo
and meter; after it the jam goes on as before.

**Listening:** **S** next to a track name is solo: you hear only that track, the export
stays the same. **Whole mix** at the bottom sets the level of everything, also in
`mix.wav` (not in the single tracks). Press **B** while playing or recording to bookmark a
moment; click its flag to go back, right-click to rename or remove it.

**Tags and status:** in the Jam menu, for example "riff, slow" and In progress. They are shown
beside the name, in Recent jams and in the exported notes.

**Drums first:** in an empty jam set the tempo (type it, or press **Tap** or the T key in
time), the meter and the number of bars (about a minute is offered), then **Add drums** and record along. After that
Bars = 0 means the drums follow the recording: they finish its last bar and play one more.

A verse and a chorus with different tempo: click where the chorus starts, press **+**
next to Section, then set its tempo and meter. A click close to a beat puts the start
exactly on it.

Everything is saved as you go. New jams are made in `Jams` in your Music folder
(**Options > Folder for new jams**). A removed track's recording stays in the jam's
`removed/` folder. Projects made with the typed commands open with **Open**.

**Language:** Options > Language. English, Serbian in Cyrillic and in Latin script. To add
another, copy `lang/en.conf` to `lang/<code>.conf`, translate the right side of the lines
and start the program again. `python3 lang/update.py` checks the files after a change and
makes `sr-Latn.conf` from `sr-Cyrl.conf`. The typed commands themselves stay in English.

Keys: Space = play / stop, Ctrl+R = record / stop, Home = back to the start,
T = tap the tempo, S = split, B = bookmark, L = loop, K = save what was just played, Delete = delete the selected part, Ctrl+Z = undo.

## An AI app (optional)

Everything works without AI. If you use one, there are two ways, and neither needs a password or a key in
this program:

**Explain**, in the reports, copies a ready question with the measured numbers. Paste it into any AI chat.
Only that text is copied.

**MCP connection:** an AI app on this computer (Claude Desktop, Claude Code or another one that supports
MCP) sees the jam that is open in the window.

1. Options > Connection with an AI app (MCP), tick the box.
2. Claude Desktop: Settings > Developer > Edit Config, paste the text from *Copy for Claude Desktop*, save,
   quit Claude completely and start it again. If the file already lists other servers, add only the
   `guitar-sketchpad` part.
   Claude Code: paste the command from *Copy for Claude Code* into a terminal.
   Another app: a local (stdio) server; the command and its arguments are shown in the same window.
3. Keep Guitar SketchPad open and ask, for example, "Look at my jam. Do the guitars get in each other's way?"

The AI app can read the jam (tracks, levels, tempo, cursor, selection), check the bass and treble, compare two
tracks and name the key and the chords. It can propose even levels or lining up two recordings: a
question opens in the window, nothing happens until you agree, and Undo works. It cannot record, delete or
open files, and never gets the recording itself. The connection is a socket file on this computer that only
your user can open; nothing listens on the network. What the AI app reads goes to its own service, like
anything you type there. If you move the program folder, copy the settings again.

A local AI works too, also without a graphics card, only more slowly. One tried combination is AnythingLLM with
Ollama (model qwen2.5:3b) and LanceDB, all on the processor. With small models *Explain* is the more reliable way.

## Voice commands (optional, experimental)

Options > Voice commands (English). Off until you turn it on; the first time it downloads about 104 MB (it
shows the progress; the Windows and the full Linux package already have it) and later works without the internet. Words: play, stop, record, save that, from the
start, loop, bookmark, undo. It needs a microphone near you, not the guitar input. It was tried only with
computer-made voices so far. The speech model comes from the sherpa-onnx project (licence CC BY 4.0) and
onnxruntime from PyPI.

**Look:** Options > Look. Retro (a desk with keys, needle meters and knobs) or Modern, each light, dark or as the system.

## Typed commands

Everything important also works in a terminal, see [docs/CLI.md](docs/CLI.md). The Linux CLI package has only the commands.

## Making changes

`sketchpad/` is the program (`sketchpad/gui/` the window), `lang/` the translations, `packaging/` makes the finished packages.
After a change of the Help text, `python packaging/manual/make_pdf.py` makes the PDF manuals again.
Tests: `python tests/test_core.py` and the other `tests/test_*.py`; they need no sound card. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Guitar SketchPad is free software under the GNU General Public License, version 3 (see [LICENSE](LICENSE)):
you may use, study, change and share it, and whoever passes it on has to give the same freedom to others. It
comes without any warranty. The same goes for the program icon and the icons in the window. Libraries it is built with: [THIRD-PARTY.md](THIRD-PARTY.md).

# Guitar SketchPad: typed commands

The whole program without the window. On Linux `./start.sh --terminal` opens a terminal where commands are typed as
`sp ...` (in the package with only the commands, just `./start.sh`), or run one directly: `./start.sh record`. On
Windows start **Guitar SketchPad Terminal**. `sp help` lists everything, `sp COMMAND --help` explains one command.
A "project" here is what the window calls a jam.

## First steps

    sp devices                       # find your USB interface
    sp config --device "USB Audio" --channel 1
    sp config --input stereo         # optional: record channels 1+2 as one stereo track
    sp new ~/Ideas/riff1
    cd ~/Ideas/riff1

(Without start.sh: `pip install -r requirements.txt` in a venv and use
`python -m sketchpad` instead of `sp`.)

## Workflow

    sp record                # Enter to stop. Free tempo, no click.
    sp analyze --ts 4/4 --apply   # tempo + first downbeat (you give the meter)
    sp drums                 # drums follow the sections
    sp record --name "Guitar 2"
    sp record --role bass
    sp compare "Guitar 1" "Guitar 2"   # level, position, frequency clashes
    sp check                 # low end / high end of the mix: mud, boom, harshness
    sp export                # mix.wav, one aligned stem per track, drums.mid, notes.txt

Verse + chorus with different tempo/meter (no gradual changes, just a hard switch):

    sp section add Verse  --start 0    --bpm 80  --ts 4/4
    sp section add Chorus --start 0:24.4 --bpm 120 --ts 3/4 --notes "bass follows melody"
    sp analyze --section Verse  --apply     # refines BPM + downbeat, keeps your meter
    sp analyze --section Chorus --apply
    sp drums

If the kick lands on the wrong beat: `section set Chorus --shift-beats 1` (or -1),
then `drums` again. Tempo/downbeat can also be typed: `--bpm`, `--downbeat 24.47`.

    sp key                   # key and chords      sp tab "Guitar 1"   # simple tab
    sp export --format mp3 --stems flac
    sp zip                   # the jam, mix, tracks, notes in one file      sp unzip jam.zip

    sp export --reaper --ardour     # also projects for these two programs
    sp level                 # all tracks equally loud, and the mix does not clip
    sp align "Guitar 1" "Guitar 2" --apply        # line the second one up with the first
    sp edit "Guitar 1" delete 0:12 0:14            # also: move, copy FROM END --to TIME
    sp drums --without 0:20-0:30  # also: --only, --everywhere, --room 30, --bars 16
    sp tag "riff, slow" --status idea

`edit` never changes a recording, only what plays where. There is no undo here, but the recordings stay in `audio/`
and `removed/`.

Other commands: `info`, `note "text"`, `mark 0:12.5 "text"`, `master -3`, `remove "Guitar 2"`,
`set "Guitar 2" --gain -3 --pan R70 --mute`, `play [--start 0:20]`,
`record --start 0:24` (play from there; the take is placed there), `import file.wav`, `import song.mp3 --reference` (heard, never exported).

## Mono or stereo

`config --input mono|stereo` sets the default; `record --stereo` or `record --mono`
overrides it for one take. Stereo records `--channel` and the next channel (1+2 by
default) into one stereo track, so stereo reverb/delay from your amp or pedal is kept.
If both sides turn out identical, the program tells you the sound is really mono.

## Pan

Every new track starts in the centre (C). Pan by hand: `set "Guitar 1" --pan L70`,
`--pan R70`, `--pan C` (numbers from -1 to 1 also work). `level` only sets levels.

## Drum MIDI

`export` also writes `export/drums.mid`: the same drum part as General MIDI notes
(kick 36, snare 38, closed hi-hat 42, channel 10), so any drum instrument plays it.
The file carries the tempo and meter of every section, with a marker per section,
and starts at the same time zero as the stems. In a DAW, import it at the project
start together with the stems and accept its tempo map. Where a section starts
mid-bar, a short x/16 bar fills the gap so every section starts on a bar line.

## Compare two tracks

`compare A B [--section Chorus] [--save]` looks at two tracks as you hear them in the
mix (gain and pan included). It starts with a short summary in plain sentences, for
example "Guitar 2 is about 4 dB quieter than Guitar 1 (sounds about 24% quieter)",
"Guitar 2 sits in the same place as Guitar 1", "Guitar 2 has 3 peaks that hit
clipping at 0:12.40, ..." or "No clipping in either recording". A problem comes with
a short tip. The comments come from fixed rules, not from AI.

The details below the summary: loudness (LUFS with `pyloudnorm`, otherwise RMS), peak,
where each track sits left/right and how wide it is, how similar the two parts are, and
the frequency bands where both are about equally loud on the same side, so they can mask
each other. This is graded: "some overlap" (normal for two guitars, mostly harmless when
they are panned apart) or "clear clash"; tips take the current panning into account.

`--save` writes the report (.txt) and a spectrum chart (.png, needs `matplotlib`) to
`analysis/` in the project folder. The file names start with date and time, so older
reports are kept. It only reports; it changes nothing.

## Check the low and high end

`check [TRACK] [--section Chorus] [--save]` checks the whole mix (or one track): how low
and how high the sound reaches, whether the low end is boomy or thin, whether the low
mids (200-500 Hz) are muddy, whether the upper mids (2-5 kHz) are bright or harsh, and
which track causes it. Plain one-line comments with a tip; when all is fine it says so.
A sketch without bass or drums is not flagged for lacking low end. `--save` writes the
report and a chart to `analysis/`, like `compare`. Fixed rules of thumb, no AI.

## Latency

While recording over existing tracks the take is shifted by the round-trip
latency so it lines up with what you heard. By default the driver-reported value is used.
- Loopback cable (interface output -> input): `sp calibrate`
- Or fine-tune by ear: `config --adjust 8` (ms, positive = take earlier)
Monitor your guitar through the interface's own headphone out (direct monitoring);
Guitar SketchPad only plays the backing tracks.

## Notes / limits

- `bpm` is quarter notes per minute, also for x/8 meters.
- Tempo/meter detection is a *suggestion*. It is solid on clear rhythmic playing and
  can be off on heavy palm-muted or sparse material (half/double tempo is the classic
  mix-up; alternatives are printed). Giving `--ts` makes it much more reliable.
- A project is a folder: `project.json` + `audio/*.wav` (48 kHz / 24-bit).

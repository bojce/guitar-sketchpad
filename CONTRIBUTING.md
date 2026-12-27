# Contributing

Thank you for wanting to help. A few things that keep this program what it is:

- It is a notebook for ideas, not a DAW. The test for a new option: would a cassette recorder at a rehearsal have it?
  The toolbar holds only what is needed while playing.
- Recordings are never changed; an edit only remembers what plays where.
- It has to stay light, so it runs on an old computer, and it has to work without the internet and without AI.

**A new function?** Please open an issue and ask before you write the code. Many good ideas will get a friendly "no", because the
program should stay small. Fixes and translations are welcome without asking. The licence lets you make your own version with anything you like.

**Translations** are the easiest way in: copy `lang/en.conf` to `lang/<code>.conf`, translate the right side of the
lines, start the program and look at it. `python3 lang/update.py` lists what is missing. Serbian: edit only
`sr-Cyrl.conf`, the Latin file is made from it. Write what a guitarist would say, not word for word.

**Code:** Python 3.10 or newer, one short comment where the reason is not obvious, a test for new behaviour. Run
`python tests/test_core.py` and the other `tests/test_*.py`; they use a pretend sound card and no screen.

By contributing you agree that your work is under the same licence, the GNU GPL version 3.

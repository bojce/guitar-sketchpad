# Libraries used by Guitar SketchPad

Guitar SketchPad itself is under the GNU GPL, version 3 (see LICENSE). It is built with the work of others:

| What | Licence | Where from |
|---|---|---|
| Python | PSF License | python.org, ready-made files from astral-sh/python-build-standalone |
| Qt 6 and PySide6 | LGPL 3 | qt.io, wiki.qt.io/Qt_for_Python |
| NumPy | BSD 3-Clause | numpy.org |
| SciPy | BSD 3-Clause | scipy.org |
| Matplotlib | Matplotlib License (PSF based) | matplotlib.org |
| sounddevice | MIT | python-sounddevice.readthedocs.io |
| PortAudio | MIT | portaudio.com |
| soundfile | BSD 3-Clause | python-soundfile.readthedocs.io |
| libsndfile, mpg123 | LGPL 2.1 | libsndfile.github.io, mpg123.de |
| LAME | LGPL 2 | lame.sourceforge.io |
| FLAC, Ogg, Vorbis, Opus | BSD 3-Clause | xiph.org |
| pyloudnorm | MIT | github.com/csteinmetz1/pyloudnorm |
| xcb-util-cursor and helpers (Linux package) | MIT | xcb.freedesktop.org |

Voice commands (downloaded only when you turn them on, or included in the full package):

| What | Licence | Where from |
|---|---|---|
| ONNX Runtime | MIT | onnxruntime.ai |
| Speech model: NVIDIA NeMo Conformer CTC small, converted by sherpa-onnx | CC BY 4.0 | catalog.ngc.nvidia.com, github.com/k2-fsa/sherpa-onnx |

The program icon and the icons in the window were drawn for Guitar SketchPad and are under the same licence as the
program, GPL 3. The lettering on the pick in the program icon uses the typeface Permanent Marker (Apache License 2.0);
only the drawn letters are in the icon, the font itself is not included.

The licence texts are in `licenses/` and, for every Python library, in its own `*.dist-info` folder under
`libs/`. The LGPL libraries are separate files, so they can be replaced with other versions of the same library.

/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Bojan Bogdanović
 *
 * The program inside Guitar SketchPad.app: runs run.py with the Python of the package, in this same process,
 * so that macOS sees one app with one name, one icon and one question about the microphone. */
#include <dlfcn.h>
#include <libgen.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#define LIBRARY "libpython3.13.dylib"
#else                                   /* only to try it out on Linux */
#include <unistd.h>
#define LIBRARY "libpython3.13.so.1.0"
#endif

int main(int argc, char **argv)
{
    char raw[PATH_MAX], self[PATH_MAX], app[PATH_MAX], run[PATH_MAX + 32], lib[PATH_MAX + 64];
#ifdef __APPLE__
    uint32_t size = sizeof raw;
    if (_NSGetExecutablePath(raw, &size) != 0)
        return 1;
#else
    ssize_t n = readlink("/proc/self/exe", raw, sizeof raw - 1);
    if (n < 0)
        return 1;
    raw[n] = 0;
#endif
    if (!realpath(raw, self))
        return 1;
    char up[PATH_MAX + 32];
    snprintf(up, sizeof up, "%s/../Resources/app", dirname(self));
    if (!realpath(up, app))
        return 1;
    snprintf(run, sizeof run, "%s/run.py", app);
    snprintf(lib, sizeof lib, "%s/python/lib/" LIBRARY, app);

    void *python = dlopen(lib, RTLD_NOW | RTLD_GLOBAL);
    if (!python) {
        fprintf(stderr, "%s\n", dlerror());
        return 1;
    }
    wchar_t *(*decode)(const char *, size_t *) = dlsym(python, "Py_DecodeLocale");
    void (*set_home)(const wchar_t *) = dlsym(python, "Py_SetPythonHome");
    int (*start)(int, char **) = dlsym(python, "Py_BytesMain");
    if (!decode || !set_home || !start)
        return 1;
    snprintf(lib, sizeof lib, "%s/python", app);
    set_home(decode(lib, NULL));

    char **args = calloc(argc + 3, sizeof *args);
    int k = 0;
    args[k++] = argv[0], args[k++] = "-I", args[k++] = run;
    for (int i = 1; i < argc; i++)
        if (strncmp(argv[i], "-psn_", 5) != 0)        /* the Finder of older systems adds this */
            args[k++] = argv[i];
    return start(k, args);
}

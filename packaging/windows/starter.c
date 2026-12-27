/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Bojan Bogdanović
 *
 * Guitar SketchPad.exe: starts python\pythonw.exe -I run.py with the same arguments. */
#include <windows.h>
#include <shobjidl.h>
#include <wchar.h>

#define ROOM 32768

static wchar_t dir[ROOM], exe[ROOM], cmd[ROOM];

int WINAPI wWinMain(HINSTANCE self, HINSTANCE prev, PWSTR args, int show)
{
    DWORD n = GetModuleFileNameW(NULL, dir, ROOM);
    wchar_t *cut = wcsrchr(dir, L'\\');
    if (n == 0 || n >= ROOM || cut == NULL || n + wcslen(args) + 200 > ROOM)
        return 1;
    *cut = 0;
    swprintf(exe, ROOM, L"%ls\\python\\pythonw.exe", dir);
    swprintf(cmd, ROOM, L"\"%ls\" -I \"%ls\\run.py\" %ls", exe, dir, args);

    STARTUPINFOW si = {.cb = sizeof si};
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(exe, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        MessageBoxW(NULL, L"The program's folder is not complete. Please run the installer again.",
                    L"Guitar SketchPad", MB_ICONWARNING);
        return 1;
    }
    AllowSetForegroundWindow(pi.dwProcessId);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}

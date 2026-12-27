; SPDX-License-Identifier: GPL-3.0-only
; Copyright (C) 2026 Bojan Bogdanović
; The Windows installer: one .exe, for one user, no administrator rights. packaging/build.py runs it with
;   makensis -DVERSION=... -DNUMBERS=... -DAPP=<finished folder> -DICON=<app.ico> -DSIDE=<side.bmp> -DOUT=<file.exe> installer.nsi
; It leaves the same folder, shortcuts and entry in Settings > Apps as sketchpad/place.py, which also removes them.
Unicode true
!include MUI2.nsh
!include FileFunc.nsh

!define NAME "Guitar SketchPad"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\GuitarSketchPad"

Name "${NAME} ${VERSION}"
OutFile "${OUT}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
ManifestDPIAware true
InstallDir "$LOCALAPPDATA\Programs\${NAME}"
InstallDirRegKey HKCU "${KEY}" "InstallLocation"
BrandingText "${NAME} ${VERSION}"
VIProductVersion "${NUMBERS}"
VIAddVersionKey /LANG=0 "ProductName" "${NAME}"
VIAddVersionKey /LANG=0 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "FileDescription" "${NAME} installer"
VIAddVersionKey /LANG=0 "CompanyName" "Bojan Bogdanović"
VIAddVersionKey /LANG=0 "LegalCopyright" "© 2026 Bojan Bogdanović, GPL v3"

!define MUI_ICON "${ICON}"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${SIDE}"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE_3LINES                       ; the Serbian titles are longer
!define MUI_FINISHPAGE_TITLE_3LINES
!define MUI_LANGDLL_ALLLANGUAGES
!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE CheckFolder
!insertmacro MUI_PAGE_DIRECTORY
!define MUI_COMPONENTSPAGE_NODESC
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\${NAME}.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Serbian"
!insertmacro MUI_LANGUAGE "SerbianLatin"

LangString S_PROGRAM ${LANG_ENGLISH} "The program"
LangString S_PROGRAM ${LANG_SERBIAN} "Програм"
LangString S_PROGRAM ${LANG_SERBIANLATIN} "Program"
LangString S_MENU ${LANG_ENGLISH} "Shortcut in the Start menu"
LangString S_MENU ${LANG_SERBIAN} "Пречица у Старт менију"
LangString S_MENU ${LANG_SERBIANLATIN} "Prečica u Start meniju"
LangString S_DESKTOP ${LANG_ENGLISH} "Shortcut on the desktop"
LangString S_DESKTOP ${LANG_SERBIAN} "Пречица на радној површини"
LangString S_DESKTOP ${LANG_SERBIANLATIN} "Prečica na radnoj površini"
LangString T_OPEN ${LANG_ENGLISH} "${NAME} is open. Close it, then choose Retry."
LangString T_OPEN ${LANG_SERBIAN} "${NAME} је отворен. Затвори га, па покушај поново."
LangString T_OPEN ${LANG_SERBIANLATIN} "${NAME} je otvoren. Zatvori ga, pa pokušaj ponovo."
LangString T_OLD ${LANG_ENGLISH} "There is already a version of the program there. It will be replaced; its settings and your jams stay."
LangString T_OLD ${LANG_SERBIAN} "Тамо већ постоји верзија програма. Биће замењена; њена подешавања и твоје свирке остају."
LangString T_OLD ${LANG_SERBIANLATIN} "Tamo već postoji verzija programa. Biće zamenjena; njena podešavanja i tvoje svirke ostaju."

Function .onInit
  !insertmacro MUI_LANGDLL_DISPLAY
FunctionEnd

; a folder with other things in it gets a folder for the program; nothing there is touched
!macro OwnFolder
  ${If} ${FileExists} "$INSTDIR\*.*"
  ${AndIfNot} ${FileExists} "$INSTDIR\sketchpad\place.py"
    ${DirState} "$INSTDIR" $0
    ${If} $0 == 1
      StrCpy $INSTDIR "$INSTDIR\${NAME}"
    ${EndIf}
  ${EndIf}
!macroend

Function CheckFolder
  !insertmacro OwnFolder
  ${If} ${FileExists} "$INSTDIR\sketchpad\place.py"
    MessageBox MB_OKCANCEL|MB_ICONINFORMATION "$(T_OLD)$\n$\n$INSTDIR" IDOK +2
    Abort
  ${EndIf}
FunctionEnd

Section "$(S_PROGRAM)" PROGRAM
  SectionIn RO
  !insertmacro OwnFolder
  again:
  ${If} ${FileExists} "$INSTDIR\python\pythonw.exe"      ; Windows does not let a running program be written to
    ClearErrors
    FileOpen $0 "$INSTDIR\python\pythonw.exe" a
    ${If} ${Errors}
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(T_OPEN)" /SD IDCANCEL IDRETRY again
      SetErrorLevel 2
      Quit
    ${EndIf}
    FileClose $0
  ${EndIf}
  ; only what a package brings; settings\ and anything the player put there stays
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\libs"
  RMDir /r "$INSTDIR\sketchpad"
  RMDir /r "$INSTDIR\lang"
  RMDir /r "$INSTDIR\icons"
  RMDir /r "$INSTDIR\licenses"
  RMDir /r "$INSTDIR\docs"
  RMDir /r "$INSTDIR\voice"
  SetOutPath "$INSTDIR"
  File /r "${APP}\*.*"
  CreateDirectory "$INSTDIR\settings"
  FileOpen $0 "$INSTDIR\settings\place.json" w
  FileWrite $0 '{"mode": "installed", "version": "${VERSION}"}'
  FileClose $0
  ${IfNot} ${FileExists} "$INSTDIR\settings\config.json"      ; the program starts in the language chosen here
    StrCpy $1 "en"
    ${If} $LANGUAGE == ${LANG_SERBIAN}
      StrCpy $1 "sr-Cyrl"
    ${ElseIf} $LANGUAGE == ${LANG_SERBIANLATIN}
      StrCpy $1 "sr-Latn"
    ${EndIf}
    FileOpen $0 "$INSTDIR\settings\config.json" w
    FileWrite $0 '{"language": "$1"}'
    FileClose $0
  ${EndIf}
  WriteRegStr HKCU "${KEY}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "Publisher" "Bojan Bogdanović"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\${NAME}.exe"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\${NAME}.exe" --uninstall'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  SectionGetSize ${PROGRAM} $0
  WriteRegDWORD HKCU "${KEY}" "EstimatedSize" $0
  SetOutPath "$PROFILE"                                         ; shortcuts start in the player's folder
SectionEnd

Section "$(S_MENU)"
  CreateShortcut "$SMPROGRAMS\${NAME}.lnk" "$INSTDIR\${NAME}.exe"
SectionEnd

Section /o "$(S_DESKTOP)"
  CreateShortcut "$DESKTOP\${NAME}.lnk" "$INSTDIR\${NAME}.exe"
SectionEnd

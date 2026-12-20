Unicode true
RequestExecutionLevel user
ManifestSupportedOS all
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

!define App "PC Health Desk"
!define Version "5.3.0"
!define Home "$LOCALAPPDATA\Programs\PC Health Desk"
!define Key "Software\Microsoft\Windows\CurrentVersion\Uninstall\PCHealthDesk"
!define Menu "$SMPROGRAMS\PC Health Desk"
Name "PC Health Desk 5.3.0"
OutFile "..\dist\PC-Health-Desk-Setup-5.3.0-x64.exe"
InstallDir "${Home}"
BrandingText "PC Health Desk  |  Windows x64"
VIProductVersion "5.3.0.0"
VIAddVersionKey /LANG=1033 "ProductName" "${App}"
VIAddVersionKey /LANG=1033 "CompanyName" "MichaelWalshe34"
VIAddVersionKey /LANG=1033 "FileDescription" "PC Health Desk per-user installer"
VIAddVersionKey /LANG=1033 "FileVersion" "${Version}"
VIAddVersionKey /LANG=1033 "ProductVersion" "${Version}"
VIAddVersionKey /LANG=1033 "LegalCopyright" "Copyright 2026 MichaelWalshe34"
SetCompressor /SOLID lzma
SetCompressorDictSize 16
ShowInstDetails show
ShowUninstDetails show

!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Install PC Health Desk"
!define MUI_WELCOMEPAGE_TEXT "Install the desktop app, command-line scanner, guide and fictional examples for this Windows account.$\r$\n$\r$\nSetup adds Start menu shortcuts and an entry in Installed apps. It never starts a scan. Connectivity tests and update checks each require your permission.$\r$\n$\r$\nClose any running copy before continuing."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TEXT "Open PC Health Desk from Start. Choose Run scan for local diagnostics or Try example for a fictional case. Save reports and snapshots when you need them. The command-line edition is included in the application folder."
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${IsNativeAMD64}
  ${OrIfNot} ${AtLeastBuild} 10240
    MessageBox MB_OK|MB_ICONSTOP "PC Health Desk requires Windows 10 or 11 x64." /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
  ; Only reuse an existing folder if a previous installation owns it.
  IfFileExists "$INSTDIR\PC-Health-Desk.exe" 0 checkFolder
  IfFileExists "$INSTDIR\Uninstall.exe" ready checkFolder
  checkFolder:
  IfFileExists "$INSTDIR\*.*" 0 ready
  MessageBox MB_OK|MB_ICONSTOP "The destination already contains unrelated files. Choose the portable edition or review the folder." /SD IDOK
  SetErrorLevel 3
  Abort
  ready:
FunctionEnd

Section "PC Health Desk"
  SetShellVarContext current
  ClearErrors
  SetOutPath "$INSTDIR"
  File "..\dist\PC-Health-Desk.exe"
  File "..\dist\PC-Health-Desk-CLI.exe"
  File "..\README.md"
  File "..\GUIDE.md"
  File "..\PC-Health-Desk-DEMO.html"
  File "..\PC-Health-Desk-Showcase.html"
  SetOutPath "$INSTDIR\examples"
  File "..\examples\DEMO-before.phd.json"
  File "..\examples\DEMO-after.phd.json"
  SetOutPath "$INSTDIR\docs"
  File "..\docs\walkthrough.png"
  File "..\docs\desktop.png"
  File "..\docs\evidence.png"
  File "..\docs\monitor.png"
  File "..\docs\history.png"
  SetOutPath "$INSTDIR\licenses"
  File "..\licenses\*.txt"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  IfErrors failed
  ; A nondefault /D= folder stages the payload without touching Windows settings.
  ${If} $INSTDIR == "${Home}"
    SetRegView 64
    WriteRegStr HKCU "${Key}" "DisplayName" "${App}"
    WriteRegStr HKCU "${Key}" "DisplayVersion" "${Version}"
    WriteRegStr HKCU "${Key}" "Publisher" "MichaelWalshe34"
    WriteRegStr HKCU "${Key}" "DisplayIcon" "$INSTDIR\PC-Health-Desk.exe"
    WriteRegStr HKCU "${Key}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${Key}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${Key}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
    WriteRegDWORD HKCU "${Key}" "NoModify" 1
    WriteRegDWORD HKCU "${Key}" "NoRepair" 1
    CreateDirectory "${Menu}"
    CreateShortcut "${Menu}\PC Health Desk.lnk" "$INSTDIR\PC-Health-Desk.exe"
    CreateShortcut "${Menu}\Fictional walkthrough.lnk" "$INSTDIR\PC-Health-Desk-Showcase.html"
    CreateShortcut "${Menu}\User guide.lnk" "$SYSDIR\notepad.exe" '"$INSTDIR\GUIDE.md"'
    IfErrors failed
  ${EndIf}
  Goto done
  failed:
  MessageBox MB_OK|MB_ICONSTOP "Setup could not finish. Close the scanner and check folder access before retrying." /SD IDOK
  SetErrorLevel 1
  Abort
  done:
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  ClearErrors
  Delete "$INSTDIR\PC-Health-Desk.exe"
  IfErrors 0 +4
  MessageBox MB_OK|MB_ICONSTOP "Close PC Health Desk and retry the uninstall." /SD IDOK
  SetErrorLevel 1
  Abort
  ${If} $INSTDIR == "${Home}"
    SetRegView 64
    Delete "${Menu}\PC Health Desk.lnk"
    Delete "${Menu}\Fictional walkthrough.lnk"
    Delete "${Menu}\User guide.lnk"
    RMDir "${Menu}"
    DeleteRegKey HKCU "${Key}"
  ${EndIf}
  ; Only remove the exact files supplied by this package. Keep reports.
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\GUIDE.md"
  Delete "$INSTDIR\PC-Health-Desk-DEMO.html"
  Delete "$INSTDIR\PC-Health-Desk-Showcase.html"
  Delete "$INSTDIR\examples\DEMO-before.phd.json"
  Delete "$INSTDIR\examples\DEMO-after.phd.json"
  RMDir "$INSTDIR\examples"
  Delete "$INSTDIR\docs\walkthrough.png"
  Delete "$INSTDIR\docs\desktop.png"
  Delete "$INSTDIR\docs\evidence.png"
  Delete "$INSTDIR\docs\monitor.png"
  Delete "$INSTDIR\docs\history.png"
  RMDir "$INSTDIR\docs"
  Delete "$INSTDIR\PC-Health-Desk-CLI.exe"
  Delete "$INSTDIR\licenses\GPL-3.0-only.txt"
  Delete "$INSTDIR\licenses\LGPL-3.0-only.txt"
  Delete "$INSTDIR\licenses\NOTICE.txt"
  Delete "$INSTDIR\licenses\NSIS.txt"
  Delete "$INSTDIR\licenses\PYINSTALLER.txt"
  Delete "$INSTDIR\licenses\PYTHON.txt"
  RMDir "$INSTDIR\licenses"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd

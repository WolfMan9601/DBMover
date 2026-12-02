; DBMover — instalador Windows autónomo (NSIS 3)
; Inclui Python + Tkinter, os drivers (fdb, psycopg2, pymysql, pyodbc)
; e o cliente Firebird (fbclient.dll, gbak, gfix, gstat, isql).
; Não precisa de internet, pip, Python nem Firebird no computador de destino.
;
; Compilar (Linux ou Windows):
;   makensis -DVERSION=1.1.1 -DPAYLOAD=/caminho/para/payload \
;            -DICON=/caminho/para/dbmover.ico scripts/dbmover_offline.nsi

Unicode True
ManifestDPIAware true
RequestExecutionLevel admin
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"

!ifndef VERSION
  !define VERSION "1.1.1"
!endif
!ifndef VERSION4
  !define VERSION4 "1.1.1.0"
!endif
!ifndef PAYLOAD
  !error "Defina -DPAYLOAD=... (pasta com python, app, fbclient e scripts)"
!endif
!ifndef ICON
  !define ICON "dbmover.ico"
!endif
!ifndef OUTFILE
  !define OUTFILE "DBMover_Setup_${VERSION}_offline.exe"
!endif

!define APPNAME "DBMover"
!define COMPANY "DBMover"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\DBMover"

Name "${APPNAME} ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "$PROGRAMFILES64\DBMover"
InstallDirRegKey HKLM "Software\DBMover" "InstallDir"
BrandingText "${APPNAME} ${VERSION} — instalação autónoma"

VIProductVersion "${VERSION4}"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "CompanyName" "${COMPANY}"
VIAddVersionKey "FileDescription" "Instalador do DBMover (com todas as dependências)"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "DBMover"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_TEXT "O DBMover foi instalado com todas as dependências.\r\n\r\nAbra-o pelo atalho do Menu Iniciar ou do Ambiente de Trabalho."

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Portuguese"
!insertmacro MUI_LANGUAGE "English"

; ------------------------------------------------------------------ instalação
Section "DBMover (obrigatório)" SecMain
  SectionIn RO
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  ; tudo: python + app + fbclient + scripts (cerca de 100 MB)
  File /r "${PAYLOAD}\*"

  ; pasta de relatórios do utilizador
  CreateDirectory "$DOCUMENTS\DBMover\relatorios"

  WriteUninstaller "$INSTDIR\Uninstall.exe"

  CreateDirectory "$SMPROGRAMS\DBMover"
  CreateShortCut "$SMPROGRAMS\DBMover\DBMover.lnk" \
    "$INSTDIR\python\pythonw.exe" '"$INSTDIR\app\main.py"' \
    "$INSTDIR\scripts\dbmover.ico" 0 SW_SHOWNORMAL "" "Copiar, manter e limpar bancos SQL"
  CreateShortCut "$SMPROGRAMS\DBMover\Linha de comandos.lnk" \
    "$INSTDIR\python\python.exe" '"$INSTDIR\app\main.py" --cli' \
    "$INSTDIR\scripts\dbmover.ico" 0
  CreateShortCut "$SMPROGRAMS\DBMover\Leia-me.lnk" "$INSTDIR\app\LEIA-ME_RAPIDO.txt"
  CreateShortCut "$SMPROGRAMS\DBMover\Desinstalar.lnk" "$INSTDIR\Uninstall.exe"

  WriteRegStr HKLM "Software\DBMover" "InstallDir" "$INSTDIR"
  WriteRegStr HKLM "${REGKEY}" "DisplayName" "${APPNAME} ${VERSION}"
  WriteRegStr HKLM "${REGKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${REGKEY}" "Publisher" "${COMPANY}"
  WriteRegStr HKLM "${REGKEY}" "DisplayIcon" "$INSTDIR\scripts\dbmover.ico"
  WriteRegStr HKLM "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${REGKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKLM "${REGKEY}" "NoRepair" 1

  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKLM "${REGKEY}" "EstimatedSize" "$0"
SectionEnd

Section "Atalho no Ambiente de Trabalho" SecDesktop
  SetShellVarContext all
  CreateShortCut "$DESKTOP\DBMover.lnk" \
    "$INSTDIR\python\pythonw.exe" '"$INSTDIR\app\main.py"' \
    "$INSTDIR\scripts\dbmover.ico" 0 SW_SHOWNORMAL "" "Copiar, manter e limpar bancos SQL"
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} \
    "Programa, Python, drivers (Firebird, PostgreSQL, MySQL, SQLite, ODBC) e ferramentas Firebird."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "Cria um atalho no Ambiente de Trabalho."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; ---------------------------------------------------------------- desinstalação
Section "Uninstall"
  SetShellVarContext all
  Delete "$DESKTOP\DBMover.lnk"
  Delete "$SMPROGRAMS\DBMover\DBMover.lnk"
  Delete "$SMPROGRAMS\DBMover\Linha de comandos.lnk"
  Delete "$SMPROGRAMS\DBMover\Leia-me.lnk"
  Delete "$SMPROGRAMS\DBMover\Desinstalar.lnk"
  RMDir "$SMPROGRAMS\DBMover"

  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\fbclient"
  RMDir /r "$INSTDIR\fb25"
  RMDir /r "$INSTDIR\scripts"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"

  DeleteRegKey HKLM "${REGKEY}"
  DeleteRegKey HKLM "Software\DBMover"
SectionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "O DBMover precisa de Windows 64 bits."
    Abort
  ${EndIf}
  SetRegView 64
FunctionEnd

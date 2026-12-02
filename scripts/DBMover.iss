; DBMover — instalador Windows (Inno Setup 6)
; Compilar:  iscc /DAppVersion=1.1.0 scripts\DBMover.iss
; Gera:      dist_instalador\DBMover_Setup_<versão>.exe
;
; O GitHub Actions (.github/workflows/build-instaladores.yml) faz isto
; automaticamente; localmente, em Windows, também se pode usar o
; "criar_exe.bat" seguido de "iscc" como acima.

#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif

#define AppName "DBMover"
#define AppExe "DBMover.exe"
#define AppUrl "https://github.com/"

[Setup]
AppId={{DF55B4F8-B98F-4E19-992C-82BA8D39E502}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=DBMover
AppPublisherURL={#AppUrl}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist_instalador
OutputBaseFilename=DBMover_Setup_{#AppVersion}
SetupIconFile=dbmover.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
MinVersion=10.0
; Não pedir reinício: o programa não instala serviços nem drivers.
RestartIfNeededByRun=no

[Languages]
Name: "portugues"; MessagesFile: "compiler:Languages\Portuguese.isl"
Name: "brasileiro"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; \
    GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Programa compilado (pasta dist\DBMover gerada pelo PyInstaller)
Source: "..\dist\DBMover\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs \
    createallsubdirs
; Linha de comandos (opcional)
Source: "..\dist\DBMover-CLI\*"; DestDir: "{app}\cli"; Flags: ignoreversion recursesubdirs \
    createallsubdirs
; Documentação e leia-me
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\VALIDACAO.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LEIA-ME_RAPIDO.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Guia rápido (txt)"; Filename: "{app}\LEIA-ME_RAPIDO.txt"
Name: "{group}\Desinstalar {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; \
    Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

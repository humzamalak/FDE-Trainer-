; Inno Setup script: wraps the PyInstaller folder build in one installer, FDE-Trainer-Setup-<version>.exe.
; Build:  iscc /DAppVersion=1.0.0 packaging\windows\installer.iss   (after PyInstaller, from the repo root)
; - Installs for the current user only (no admin rights), to %LOCALAPPDATA%\Programs\FDE Trainer.
; - Your data and settings are in %LOCALAPPDATA%\FDE Trainer (server/launcher.py). An update or an
;   uninstall does not touch that folder.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6B0C2B7E-6E7C-4C61-9D3E-FDE7A1E0E001}
AppName=FDE Trainer
AppVersion={#AppVersion}
AppPublisher=FDE Trainer
DefaultDirName={localappdata}\Programs\FDE Trainer
DefaultGroupName=FDE Trainer
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=FDE-Trainer-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
UninstallDisplayName=FDE Trainer
SetupIconFile=..\..\static\favicon.ico
UninstallDisplayIcon={app}\FDE Trainer.exe

[Tasks]
Name: "desktopicon"; Description: "Make a desktop shortcut"; GroupDescription: "Shortcuts:"

[Dirs]
Name: "{localappdata}\FDE Trainer"; Flags: uninsneveruninstall

[Files]
Source: "..\..\dist\FDE Trainer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; An update replaces the lessons and the app files completely (a removed lesson must not stay).
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\FDE Trainer"; Filename: "{app}\FDE Trainer.exe"
Name: "{group}\Your data folder"; Filename: "{localappdata}\FDE Trainer"
Name: "{group}\Uninstall FDE Trainer"; Filename: "{uninstallexe}"
Name: "{autodesktop}\FDE Trainer"; Filename: "{app}\FDE Trainer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FDE Trainer.exe"; Description: "Start FDE Trainer now"; Flags: nowait postinstall skipifsilent

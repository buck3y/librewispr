; dist\sotto -> release\Sotto-VERSION-setup.exe    iscc /DVersion=0.2.0 packaging\windows.iss
[Setup]
AppId={{6E0B8C52-6F0F-4C2C-9B1C-0B6C2D6A5F11}
AppName=Sotto
AppVersion={#Version}
AppPublisher=Sotto contributors
AppPublisherURL=https://github.com/buck3y/sotto
DefaultDirName={autopf}\Sotto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
OutputDir=..\release
OutputBaseFilename=Sotto-{#Version}-setup
SetupIconFile=..\build\icon.ico
UninstallDisplayIcon={app}\Sotto.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Files]
Source: "..\dist\sotto\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Sotto"; Filename: "{app}\Sotto.exe"

[Run]
Filename: "{app}\Sotto.exe"; Description: "Open Sotto"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Sotto.exe"; Parameters: "quit"; RunOnceId: "quit"; Flags: runhidden

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Sotto"; Flags: uninsdeletevalue dontcreatekey

; dist\sotto -> release\LibreWispr-VERSION-setup.exe    iscc /DVersion=0.2.0 packaging\windows.iss
[Setup]
AppId={{6E0B8C52-6F0F-4C2C-9B1C-0B6C2D6A5F11}
AppName=LibreWispr
AppVersion={#Version}
AppPublisher=LibreWispr contributors
AppPublisherURL=https://librewispr.org
VersionInfoVersion={#Version}
VersionInfoProductName=LibreWispr
VersionInfoProductVersion={#Version}
VersionInfoDescription=LibreWispr Setup
DefaultDirName={autopf}\LibreWispr
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
OutputDir=..\release
OutputBaseFilename=LibreWispr-{#Version}-setup
SetupIconFile=..\build\icon.ico
UninstallDisplayIcon={app}\LibreWispr.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Files]
Source: "..\dist\sotto\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; what the version before the new name left behind
Type: files; Name: "{app}\Sotto.exe"
Type: files; Name: "{autoprograms}\Sotto.lnk"

[Icons]
Name: "{autoprograms}\LibreWispr"; Filename: "{app}\LibreWispr.exe"

[Run]
Filename: "{app}\LibreWispr.exe"; Description: "Open LibreWispr"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\LibreWispr.exe"; Parameters: "quit"; RunOnceId: "quit"; Flags: runhidden

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "LibreWispr"; Flags: uninsdeletevalue dontcreatekey

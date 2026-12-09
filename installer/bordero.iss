; Installer di Borderò per Windows (Inno Setup 6).
; Si compila su GitHub Actions dopo PyInstaller:  iscc /DAppVersion=0.1 installer\bordero.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{5B7E2C41-9D3A-4F6B-A8E1-B0DE70BD0001}
AppName=Borderò
AppVersion={#AppVersion}
AppVerName=Borderò {#AppVersion}
AppPublisher=AudioLab
AppPublisherURL=https://github.com/paolopapinutto-rgb/Bordero
DefaultDirName={localappdata}\Programs\Bordero
DefaultGroupName=Borderò
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\installer_out
OutputBaseFilename=Bordero_Setup
UninstallDisplayIcon={app}\Bordero.exe
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\Bordero\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\LEGGIMI.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\Istruzioni.pdf"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\Borderò"; Filename: "{app}\Bordero.exe"
Name: "{group}\Istruzioni di Borderò"; Filename: "{app}\Istruzioni.pdf"
Name: "{group}\Disinstalla Borderò"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Borderò"; Filename: "{app}\Bordero.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Bordero.exe"; Description: "{cm:LaunchProgram,Borderò}"; Flags: nowait postinstall skipifsilent

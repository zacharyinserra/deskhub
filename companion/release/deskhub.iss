; Inno Setup script for the Desk Hub companion. build.ps1 compiles it with
; /DAppVersion, /DSourceDir (the PyInstaller folder), /DOutputDir, /DIconFile and /DLicenseFile.
; Installs per user (no admin prompt) to %LOCALAPPDATA%\Programs\DeskHub.
; config.toml lives in %APPDATA%\DeskHub and is kept on uninstall.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B1E7C2A-4D8F-4E0B-9C3A-DE5B7A21F0C4}
AppName=Desk Hub
AppVersion={#AppVersion}
AppVerName=Desk Hub {#AppVersion}
AppPublisher=Desk Hub
DefaultDirName={autopf}\DeskHub
DefaultGroupName=Desk Hub
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=DeskHub-{#AppVersion}-setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\deskhub.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
LicenseFile={#LicenseFile}

[Tasks]
Name: "startup"; Description: "Start the companion when I sign in to Windows"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Desk Hub"; Filename: "{app}\deskhub.exe"; Parameters: "--tray"
Name: "{group}\Desk Hub settings"; Filename: "{app}\deskhub-cli.exe"; Parameters: "config"
Name: "{group}\Desk Hub setup"; Filename: "{app}\deskhub-cli.exe"; Parameters: "setup"
Name: "{group}\Uninstall Desk Hub"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Desk Hub"; Filename: "{app}\deskhub.exe"; Parameters: "--tray"; Tasks: desktopicon
; Same name as `deskhub-cli install` makes, so the tray menu sees it.
Name: "{userstartup}\Desk Hub companion"; Filename: "{app}\deskhub.exe"; Parameters: "--tray"; \
    WorkingDir: "{app}"; Comment: "Desk Hub companion"; Tasks: startup

[Run]
Filename: "{app}\deskhub-cli.exe"; Parameters: "setup"; Description: "Run setup now (connect to the board)"; \
    Flags: postinstall nowait skipifsilent unchecked
Filename: "{app}\deskhub.exe"; Parameters: "--tray"; Description: "Start Desk Hub"; \
    Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /F /IM deskhub.exe"; Flags: runhidden; RunOnceId: "StopCompanion"

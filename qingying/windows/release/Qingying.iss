#ifndef AppVersionText
  #error Run build.ps1 to set the release version.
#endif
#ifndef PayloadDir
  #error Run build.ps1 to prepare the installer payload.
#endif

[Setup]
AppId=QingyingWindows
AppName=清影
AppVersion={#AppVersionText}
AppPublisher=shanhaiguanwu
DefaultDirName={localappdata}\Programs\Qingying
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayIcon={app}\qingying.exe
SetupIconFile=..\runner\resources\app_icon.ico
OutputBaseFilename=Qingying-{#AppVersionText}-windows-x64-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\清影"; Filename: "{app}\qingying.exe"; WorkingDir: "{app}"

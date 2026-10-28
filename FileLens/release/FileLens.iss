#ifndef PayloadDir
  #error PayloadDir must point to the self-contained payload
#endif
#ifndef OutputPath
  #error OutputPath must point to the output directory
#endif
#define AppVersion "1.2.0"
[Setup]
AppId={{691B2E61-FE55-46B7-8440-9B43237F86A9}
AppName=FileLens
AppVersion={#AppVersion}
AppPublisher=FileLens
AppPublisherURL=https://github.com/shanhaiguanwu/Codex_workspace
AppSupportURL=https://github.com/shanhaiguanwu/Codex_workspace/issues
DefaultDirName={localappdata}\Programs\FileLens
DefaultGroupName=FileLens
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
OutputDir={#OutputPath}
OutputBaseFilename=FileLens-{#AppVersion}-win-x64-Setup
SetupIconFile=..\Assets\FileLens.ico
UninstallDisplayIcon={app}\FileLens.exe
Compression=lzma2/ultra64
LZMADictionarySize=131072
LZMANumFastBytes=128
LZMANumBlockThreads=1
LZMAUseSeparateProcess=yes
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
InfoBeforeFile=installer-notes.txt
[Languages]
Name: "chinesesimp"; MessagesFile: "ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "contextmenu"; Description: "添加“使用 FileLens 预览”右键菜单（Windows 11 位于“显示更多选项”）"; GroupDescription: "集成选项："
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："; Flags: unchecked
[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs sortfilesbyextension
[Icons]
Name: "{userprograms}\FileLens"; Filename: "{app}\FileLens.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\FileLens"; Filename: "{app}\FileLens.exe"; WorkingDir: "{app}"; Tasks: desktopicon
[Registry]
Root: HKCU; Subkey: "Software\Classes\*\shell\FileLensPreview"; ValueType: string; ValueName: ""; ValueData: "使用 FileLens 预览"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\*\shell\FileLensPreview"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\FileLens.exe"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\*\shell\FileLensPreview"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Single"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\*\shell\FileLensPreview\command"; ValueType: string; ValueName: ""; ValueData: """{app}\FileLens.exe"" ""%1"""; Tasks: contextmenu
[Run]
Filename: "{app}\runtime\python.exe"; Parameters: "-B ""{app}\cleanup_legacy.py"""; Flags: runhidden waituntilterminated
Filename: "{app}\FileLens.exe"; Description: "启动 FileLens"; Flags: nowait postinstall skipifsilent

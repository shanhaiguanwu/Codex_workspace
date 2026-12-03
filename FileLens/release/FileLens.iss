#ifndef PayloadDir
  #error PayloadDir must point to the self-contained payload
#endif
#ifndef OutputPath
  #error OutputPath must point to the output directory
#endif
#define AppVersion "1.3.4"
[Setup]
AppId={code:FileLensInstallId}
AppName=FileLens
AppVersion={#AppVersion}
AppPublisher=FileLens
AppPublisherURL=https://github.com/shanhaiguanwu/Codex_workspace
AppSupportURL=https://github.com/shanhaiguanwu/Codex_workspace/issues
DefaultDirName={code:FileLensInstallDirectory}
DefaultGroupName=FileLens
DisableProgramGroupPage=yes
AllowNoIcons=yes
UsePreviousLanguage=no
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
ChangesAssociations=yes
InfoBeforeFile=installer-notes.txt
[Languages]
Name: "chinesesimp"; MessagesFile: "ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "contextmenu"; Description: "添加 FileLens 右键菜单和“打开方式”入口"; GroupDescription: "集成选项："; Check: not IsLocalPackageTest
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："; Flags: unchecked; Check: not IsLocalPackageTest
[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs sortfilesbyextension
[Icons]
Name: "{userprograms}\FileLens"; Filename: "{app}\FileLens.exe"; WorkingDir: "{app}"; Check: not WizardNoIcons and not IsLocalPackageTest
Name: "{userdesktop}\FileLens"; Filename: "{app}\FileLens.exe"; WorkingDir: "{app}"; Tasks: desktopicon
[Registry]
Root: HKCU; Subkey: "Software\Classes\FileLens.Document"; ValueType: string; ValueName: ""; ValueData: "FileLens 文件预览"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\FileLens.Document\Application"; ValueType: string; ValueName: "ApplicationName"; ValueData: "FileLens"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\FileLens.Document\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\FileLens.exe"",0"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\FileLens.Document\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\FileLens.exe"" ""%1"""; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\.txt\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.md\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.log\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.json\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.xml\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.csv\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.tsv\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.html\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.htm\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.png\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.jpg\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.jpeg\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.gif\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.webp\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.doc\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.docx\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.xls\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.xlsx\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.ppt\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.pptx\OpenWithProgids"; ValueType: string; ValueName: "FileLens.Document"; ValueData: ""; Tasks: contextmenu; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\*\shell\FileLensPreview"; ValueType: string; ValueName: ""; ValueData: "使用 FileLens 预览"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\*\shell\FileLensPreview"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\FileLens.exe"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\*\shell\FileLensPreview"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Single"; Tasks: contextmenu
Root: HKCU; Subkey: "Software\Classes\*\shell\FileLensPreview\command"; ValueType: string; ValueName: ""; ValueData: """{app}\FileLens.exe"" ""%1"""; Tasks: contextmenu
[Run]
Filename: "{app}\runtime\python.exe"; Parameters: "-B ""{app}\cleanup_legacy.py"""; Flags: runhidden waituntilterminated
Filename: "{app}\FileLens.exe"; Description: "启动 FileLens"; Flags: nowait postinstall skipifsilent

[Code]
function IsLocalPackageTest: Boolean;
begin
  Result := ExpandConstant('{param:FILELENSLOCALTEST|0}') = '1';
end;

function FileLensInstallId(Param: String): String;
begin
  if IsLocalPackageTest then
    Result := 'FileLens.LocalValidation.1.3.4'
  else
    Result := '{691B2E61-FE55-46B7-8440-9B43237F86A9}';
end;

function FileLensInstallDirectory(Param: String): String;
begin
  if IsLocalPackageTest then
    Result := ExpandConstant('{localappdata}\Programs\FileLens.LocalValidation')
  else
    Result := ExpandConstant('{localappdata}\Programs\FileLens');
end;

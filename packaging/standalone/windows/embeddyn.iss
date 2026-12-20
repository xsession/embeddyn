; Inno Setup script of the standalone embeddyn program for Windows: a per-user install that needs no administrator.
; tools/deploy.py runs it (`python tools/deploy.py build --target windows --installer`):
;   iscc /DAppVersion=0.2.0 /DSourceDir=<dist\embeddyn> /DOutputDir=<release> /DRepoDir=<checkout> embeddyn.iss
; It installs the one-folder build in %LOCALAPPDATA%\Programs\Embeddyn, adds a Start menu entry (the Lab in the
; browser, with a console window that shows its address and stops it on close), optionally a desktop icon and the
; `embeddyn` command on the user PATH, and registers an uninstaller under Apps & features.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppNumericVersion
  #define AppNumericVersion "0.0.0"
#endif
#ifndef SourceDir
  #error Pass /DSourceDir=<the one-folder build, dist\embeddyn>
#endif
#ifndef OutputDir
  #define OutputDir "."
#endif
#ifndef RepoDir
  #define RepoDir "..\..\.."
#endif

[Setup]
AppId={{6B0F1E2A-5C7D-4E8B-9A3F-E3B1D0C2A471}
AppName=Embeddyn
AppVersion={#AppVersion}
AppVerName=Embeddyn {#AppVersion}
VersionInfoVersion={#AppNumericVersion}
AppPublisher=Embeddyn
DefaultDirName={localappdata}\Programs\Embeddyn
DefaultGroupName=Embeddyn
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=embeddyn-{#AppVersion}-windows-x64-setup
SetupIconFile={#RepoDir}\packaging\icons\embeddyn.ico
UninstallDisplayIcon={app}\embeddyn.exe
UninstallDisplayName=Embeddyn {#AppVersion}
LicenseFile={#RepoDir}\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop icon"; GroupDescription: "Additional icons:"; Flags: unchecked
Name: "addtopath"; Description: "Add the &embeddyn command to my PATH"; GroupDescription: "Command line:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; a new version replaces the bundled files of the old one (user data lives in %LOCALAPPDATA%\CodeLayer\embeddyn)
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\Embeddyn Lab"; Filename: "{app}\embeddyn.exe"; WorkingDir: "{userdocs}"; Comment: "The embeddyn Lab in your browser"
Name: "{group}\Embeddyn command prompt"; Filename: "{cmd}"; Parameters: "/k ""{app}\embeddyn.exe"" --help"; WorkingDir: "{userdocs}"
Name: "{group}\Uninstall Embeddyn"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Embeddyn Lab"; Filename: "{app}\embeddyn.exe"; WorkingDir: "{userdocs}"; Tasks: desktopicon

[Run]
Filename: "{app}\embeddyn.exe"; Description: "Open the Embeddyn Lab now"; WorkingDir: "{userdocs}"; Flags: nowait postinstall skipifsilent

[Code]
const
  EnvKey = 'Environment';

function PathHas(Paths, Dir: string): Boolean;
begin
  Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Paths) + ';') > 0;
end;

procedure AddToPath(Dir: string);
var
  Paths: string;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, EnvKey, 'Path', Paths) then
    Paths := '';
  if PathHas(Paths, Dir) then
    exit;
  if (Paths <> '') and (Copy(Paths, Length(Paths), 1) <> ';') then
    Paths := Paths + ';';
  RegWriteExpandStringValue(HKEY_CURRENT_USER, EnvKey, 'Path', Paths + Dir);
end;

procedure RemoveFromPath(Dir: string);
var
  Paths: string;
  At: Integer;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, EnvKey, 'Path', Paths) then
    exit;
  Paths := ';' + Paths + ';';
  At := Pos(';' + Uppercase(Dir) + ';', Uppercase(Paths));
  if At = 0 then
    exit;
  Delete(Paths, At, Length(Dir) + 1);
  Paths := Copy(Paths, 2, Length(Paths) - 2);
  RegWriteExpandStringValue(HKEY_CURRENT_USER, EnvKey, 'Path', Paths);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('addtopath') then
    AddToPath(ExpandConstant('{app}'));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    RemoveFromPath(ExpandConstant('{app}'));
end;

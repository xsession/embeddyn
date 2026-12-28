; Inno Setup script of the standalone embeddyn program for Windows: a per-user install that needs no administrator.
; tools/deploy.py runs it (`python tools/deploy.py build --target windows --installer`):
;   iscc /DAppVersion=0.2.0 /DSourceDir=<dist\embeddyn> /DOutputDir=<release> /DRepoDir=<checkout> embeddyn.iss
; It installs the one-folder build in %LOCALAPPDATA%\Programs\Embeddyn, adds a Start menu entry (the Lab in the
; browser, with a console window that shows its address and stops it on close), optionally a desktop icon and the
; `embeddyn` command on the user PATH, and registers an uninstaller under Apps & features.
; The components page offers the outside tools (`embeddyn services`, embeddyn/services.py; a test keeps the list equal
; to the catalog): the ticked ones are downloaded from this version's GitHub release, checked against its SHA256SUMS
; and unpacked into %LOCALAPPDATA%\CodeLayer\embeddyn\services. A "services" folder beside the setup program, with the
; archives and SHA256SUMS, is used instead of the download (offline installs).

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

[Types]
Name: "full"; Description: "Embeddyn and the recommended tools"
Name: "compact"; Description: "Embeddyn only (add tools later: embeddyn services install)"
Name: "custom"; Description: "Choose"; Flags: iscustom

[Components]
Name: "main"; Description: "Embeddyn: the Lab and the command line"; Types: full compact custom; Flags: fixed
Name: "tools"; Description: "Outside tools, downloaded from the release (several hundred MB)"; Types: full custom
Name: "tools\renode"; Description: "Renode (embeddyn build): emulates the boards: the fork with embeddyn's cores and platforms"; Types: full custom
Name: "tools\openocd"; Description: "OpenOCD (embeddyn build): flashes and debugs real boards, dsPIC and C2000 included"; Types: full custom
Name: "tools\arm_gcc"; Description: "Arm GNU toolchain: arm-none-eabi-gcc and GDB: builds and debugs Cortex-M firmware"; Types: full custom
Name: "tools\gdb_mcu"; Description: "GDB for dsPIC, C28x and AVR: pic30-elf-gdb, c28x-elf-gdb, avr-gdb with their objdump"; Types: full custom
Name: "tools\node"; Description: "Node.js: runs the web tools the Lab shows in its workspaces"; Types: full custom
Name: "tools\pin_configurator"; Description: "Pin configurator: the Pins workspace, with a Python of its own (Flask, pdfplumber)"; Types: full custom
Name: "tools\openhdl"; Description: "OpenHDL Designer: the HDL workspace"; Types: full custom
Name: "tools\routecore"; Description: "RouteCore harness editor: the Harness workspace"; Types: full custom
Name: "tools\uidesigner"; Description: "Universal UI Designer: the UI workspace"; Types: full custom
Name: "tools\openocd_studio"; Description: "OpenOCD Studio: the Debug probe workspace"; Types: full custom
Name: "tools\openfpgaloader"; Description: "openFPGALoader and its Control Center: programs FPGAs; the FPGA loader workspace"; Types: full custom
Name: "tools\ngspice"; Description: "ngspice 47: the circuit simulator behind the analog parts"; Types: full custom
Name: "tools\pyontrust"; Description: "Test bench: the Bench workspace, measures real boards"; Types: custom; Flags: dontinheritcheck
Name: "tools\solidcraft"; Description: "SolidCraft: the Mechanical workspace: CAD and the flow solver"; Types: custom; Flags: dontinheritcheck
Name: "tools\system_monitor"; Description: "System Monitor: the Computer workspace: sensors, health and tests of this computer"; Types: full custom
Name: "tools\fpga_tools"; Description: "OSS CAD Suite: Yosys, nextpnr and the FPGA build flow (about 1.5 GB unpacked)"; Types: custom; Flags: dontinheritcheck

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
; in a console that shows the progress and, if something fails, stays open on the error
Filename: "{cmd}"; Parameters: "/c """"{app}\embeddyn.exe"" services install {code:ToolList}{code:ToolSource} || pause"""; WorkingDir: "{app}"; StatusMsg: "Downloading and installing the outside tools..."; Check: ToolsChosen; Flags: waituntilterminated
Filename: "{app}\embeddyn.exe"; Description: "Open the Embeddyn Lab now"; WorkingDir: "{userdocs}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\embeddyn.exe"; Parameters: "services remove all"; RunOnceId: "RemoveTools"; Flags: runhidden waituntilterminated

[Code]
const
  EnvKey = 'Environment';

// the services ticked on the components page, as `embeddyn services install` names them
function ToolList(Param: string): string;
begin
  Result := '';
  if WizardIsComponentSelected('tools\renode') then Result := Result + ' renode';
  if WizardIsComponentSelected('tools\openocd') then Result := Result + ' openocd';
  if WizardIsComponentSelected('tools\arm_gcc') then Result := Result + ' arm-gcc';
  if WizardIsComponentSelected('tools\gdb_mcu') then Result := Result + ' gdb-mcu';
  if WizardIsComponentSelected('tools\node') then Result := Result + ' node';
  if WizardIsComponentSelected('tools\pin_configurator') then Result := Result + ' pin-configurator';
  if WizardIsComponentSelected('tools\openhdl') then Result := Result + ' openhdl';
  if WizardIsComponentSelected('tools\routecore') then Result := Result + ' routecore';
  if WizardIsComponentSelected('tools\uidesigner') then Result := Result + ' uidesigner';
  if WizardIsComponentSelected('tools\openocd_studio') then Result := Result + ' openocd-studio';
  if WizardIsComponentSelected('tools\openfpgaloader') then Result := Result + ' openfpgaloader';
  if WizardIsComponentSelected('tools\ngspice') then Result := Result + ' ngspice';
  if WizardIsComponentSelected('tools\pyontrust') then Result := Result + ' pyontrust';
  if WizardIsComponentSelected('tools\solidcraft') then Result := Result + ' solidcraft';
  if WizardIsComponentSelected('tools\system_monitor') then Result := Result + ' system-monitor';
  if WizardIsComponentSelected('tools\fpga_tools') then Result := Result + ' fpga-tools';
  Result := Trim(Result);
end;

function ToolsChosen: Boolean;
begin
  Result := ToolList('') <> '';
end;

// an offline install: the archives in a "services" folder beside the setup program
function ToolSource(Param: string): string;
begin
  Result := '';
  if FileExists(ExpandConstant('{src}\services\SHA256SUMS')) then
    Result := ' --from "' + ExpandConstant('{src}\services') + '"';
end;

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

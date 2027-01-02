; Inno Setup script of the standalone embeddyn program for Windows: a per-user install that needs no administrator.
; tools/deploy.py runs it (`python tools/deploy.py build --target windows --installer`):
;   iscc /DAppVersion=0.2.0 /DSourceDir=<dist\embeddyn> /DOutputDir=<release> /DRepoDir=<checkout> embeddyn.iss
; It installs the one-folder build in %LOCALAPPDATA%\Programs\Embeddyn, adds a Start menu entry (the Lab in the
; browser, with a console window that shows its address and stops it on close), optionally a desktop icon and the
; `embeddyn` command on the user PATH, and registers an uninstaller under Apps & features.
; The components page offers the modules of embeddyn/modules.py (`python tools/deploy.py components` writes them here; the
; check compares). `embeddyn modules install` keeps the choice, so that the Lab shows only those workspaces, and
; downloads the tools of the ticked ones from this version's GitHub release, checked against its SHA256SUMS, into
; %LOCALAPPDATA%\CodeLayer\embeddyn\services. A "services" folder beside the setup program, with the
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
Name: "full"; Description: "Recommended modules"
Name: "everything"; Description: "Everything"
Name: "compact"; Description: "Only the Lab (add modules later in the Lab, under Modules)"
Name: "custom"; Description: "Choose"; Flags: iscustom

[Components]
Name: "main"; Description: "The Lab and the command line"; Types: full everything compact custom; Flags: fixed
; modules.py: components
Name: "firmware"; Description: "Firmware"; Types: full everything custom
Name: "firmware\emulation"; Description: "Emulate boards: Runs real firmware on emulated chips (Renode), and shows where it spends its time"; Types: full everything custom
Name: "firmware\compiler"; Description: "Compile for Arm: The Arm GNU toolchain with its GDB, for Cortex-M firmware"; Types: full everything custom
Name: "firmware\pins"; Description: "Pins and clocks: The pin configurator, with devicetree and clock tree"; Types: full everything custom
Name: "firmware\states"; Description: "State machines: Draws state machines, checks them and writes their code (CHSM)"; Types: full everything custom
Name: "firmware\control"; Description: "Controllers: Designs PID, LQR and Kalman controllers"; Types: full everything custom
Name: "firmware\leds"; Description: "LED effects: Effects and playlists for addressable LEDs"; Types: everything; Flags: dontinheritcheck
Name: "firmware\screens"; Description: "Operator screens: The visual designer for panels and displays"; Types: everything; Flags: dontinheritcheck
Name: "firmware\debug"; Description: "Flash and debug real boards: OpenOCD and its Studio, for JTAG and SWD probes"; Types: everything; Flags: dontinheritcheck
Name: "firmware\gdb"; Description: "GDB for dsPIC, C28x and AVR: Debuggers for chips that are not Arm"; Types: everything; Flags: dontinheritcheck
Name: "fpga"; Description: "FPGA"; Types: everything
Name: "fpga\fpga"; Description: "FPGA design: OpenHDL Designer: diagrams, registers, simulation, and a debugger for the emulated FPGA"; Types: everything; Flags: dontinheritcheck
Name: "fpga\fpga_build"; Description: "FPGA build tools: Yosys, nextpnr and friends (OSS CAD Suite). About 1.5 GB when unpacked"; Types: everything; Flags: dontinheritcheck
Name: "fpga\fpga_loader"; Description: "Program FPGAs: openFPGALoader and its Control Center"; Types: everything; Flags: dontinheritcheck
Name: "electronics"; Description: "Electronics and mechanics"; Types: everything
Name: "electronics\harness"; Description: "Wiring harness: Cables, connectors and their lengths (RouteCore)"; Types: everything; Flags: dontinheritcheck
Name: "electronics\analog"; Description: "Analog circuits: The ngspice circuit simulator"; Types: everything; Flags: dontinheritcheck
Name: "electronics\rf"; Description: "Radio and EMC: Filters, matching, antennas and limits"; Types: everything; Flags: dontinheritcheck
Name: "electronics\mechanical"; Description: "3-D CAD and physics: SolidCraft: parts, assemblies, flow, heat and strength"; Types: everything; Flags: dontinheritcheck
Name: "electronics\fan"; Description: "Fan design: Shapes quiet blowers and searches for better ones"; Types: everything; Flags: dontinheritcheck
Name: "electronics\gears"; Description: "Gears and pulleys: Designs gears, racks, planetary sets and belt pulleys that run together, and writes their files"; Types: everything; Flags: dontinheritcheck
Name: "electronics\watch"; Description: "Mechanical watch: Designs a mechanical watch, shows it running, and measures its rate, amplitude and power reserve"; Types: everything; Flags: dontinheritcheck
Name: "electronics\laser"; Description: "Laser cutter and engraver: Draws, opens and prepares what a laser cuts, and runs the machine"; Types: everything; Flags: dontinheritcheck
Name: "electronics\slicer"; Description: "3-D printing: Slices models for 3-D printers with OrcaSlicer, which it downloads at the first use"; Types: everything; Flags: dontinheritcheck
Name: "test"; Description: "Test and measure"; Types: full everything custom
Name: "test\bench"; Description: "Measure real boards: The test bench, and the HackRF radio (pyontrust)"; Types: everything; Flags: dontinheritcheck
Name: "test\hardware"; Description: "Real hardware in a run: Real sensors and motors beside the simulated ones"; Types: full everything custom
Name: "test\computer"; Description: "This computer: Temperatures, load, disks, drivers and tests (System Monitor)"; Types: everything; Flags: dontinheritcheck
Name: "simulation"; Description: "Simulation"; Types: full everything custom
Name: "simulation\mechanisms"; Description: "Moving mechanisms: Bodies, joints and contacts (MuJoCo)"; Types: full everything custom
Name: "simulation\power"; Description: "Power use: Where, when and for what a machine needs power"; Types: full everything custom
Name: "simulation\hall"; Description: "Production hall: When orders are ready, tool wear and bottlenecks"; Types: everything; Flags: dontinheritcheck
Name: "simulation\cryo"; Description: "Cryogenics: Designs cryostats for MRI magnets, quantum computers and labs"; Types: everything; Flags: dontinheritcheck
Name: "simulation\drone"; Description: "Drones: Fly, race and build FPV drones"; Types: everything; Flags: dontinheritcheck
Name: "simulation\discs"; Description: "Discs and floppies: Emulated disc writer and floppy drive"; Types: everything; Flags: dontinheritcheck
; modules.py: end of components

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop icon"; GroupDescription: "Additional icons:"; Flags: unchecked
Name: "addtopath"; Description: "Add the &embeddyn command to my PATH"; GroupDescription: "Command line:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; a new version replaces the bundled files of the old one (user data lives in %LOCALAPPDATA%\CodeLayer\embeddyn)
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\desktop"

[Icons]
#ifexist SourceDir + "\desktop\embeddyn-lab.exe"
  #define LabProgram "desktop\embeddyn-lab.exe"
#else
  #define LabProgram "embeddyn.exe"
#endif
Name: "{group}\Embeddyn Lab"; Filename: "{app}\{#LabProgram}"; IconFilename: "{app}\embeddyn.exe"; WorkingDir: "{userdocs}"; Comment: "The embeddyn Lab in a window of its own"
Name: "{group}\Embeddyn Lab in the browser"; Filename: "{app}\embeddyn.exe"; WorkingDir: "{userdocs}"; Comment: "The embeddyn Lab in your browser"
Name: "{group}\Embeddyn command prompt"; Filename: "{cmd}"; Parameters: "/k ""{app}\embeddyn.exe"" --help"; WorkingDir: "{userdocs}"
Name: "{group}\Uninstall Embeddyn"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Embeddyn Lab"; Filename: "{app}\{#LabProgram}"; IconFilename: "{app}\embeddyn.exe"; WorkingDir: "{userdocs}"; Tasks: desktopicon

[Run]
; in a console that shows the progress and, if something fails, stays open on the error (not in a silent installation). Tools of modules that are not
; ticked stay on the disk: the Lab's Modules window can remove them
Filename: "{cmd}"; Parameters: "/c """"{app}\embeddyn.exe"" modules install lab{code:ModuleList} --only --keep-tools{code:ToolSource}{code:OnTrouble}"""; WorkingDir: "{app}"; StatusMsg: "Downloading and installing the tools of the modules..."; Flags: waituntilterminated
Filename: "{app}\{#LabProgram}"; Description: "Open the Embeddyn Lab now"; WorkingDir: "{userdocs}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\embeddyn.exe"; Parameters: "services remove all"; RunOnceId: "RemoveTools"; Flags: runhidden waituntilterminated

[Code]
const
  EnvKey = 'Environment';

// the modules ticked on the components page, as `embeddyn modules install` names them
function ModuleList(Param: string): string;
begin
  Result := '';
  // modules.py: ticked
  if WizardIsComponentSelected('firmware\emulation') then Result := Result + ' emulation';
  if WizardIsComponentSelected('firmware\compiler') then Result := Result + ' compiler';
  if WizardIsComponentSelected('firmware\pins') then Result := Result + ' pins';
  if WizardIsComponentSelected('firmware\states') then Result := Result + ' states';
  if WizardIsComponentSelected('firmware\control') then Result := Result + ' control';
  if WizardIsComponentSelected('firmware\leds') then Result := Result + ' leds';
  if WizardIsComponentSelected('firmware\screens') then Result := Result + ' screens';
  if WizardIsComponentSelected('firmware\debug') then Result := Result + ' debug';
  if WizardIsComponentSelected('firmware\gdb') then Result := Result + ' gdb';
  if WizardIsComponentSelected('fpga\fpga') then Result := Result + ' fpga';
  if WizardIsComponentSelected('fpga\fpga_build') then Result := Result + ' fpga-build';
  if WizardIsComponentSelected('fpga\fpga_loader') then Result := Result + ' fpga-loader';
  if WizardIsComponentSelected('electronics\harness') then Result := Result + ' harness';
  if WizardIsComponentSelected('electronics\analog') then Result := Result + ' analog';
  if WizardIsComponentSelected('electronics\rf') then Result := Result + ' rf';
  if WizardIsComponentSelected('electronics\mechanical') then Result := Result + ' mechanical';
  if WizardIsComponentSelected('electronics\fan') then Result := Result + ' fan';
  if WizardIsComponentSelected('electronics\gears') then Result := Result + ' gears';
  if WizardIsComponentSelected('electronics\watch') then Result := Result + ' watch';
  if WizardIsComponentSelected('electronics\laser') then Result := Result + ' laser';
  if WizardIsComponentSelected('electronics\slicer') then Result := Result + ' slicer';
  if WizardIsComponentSelected('test\bench') then Result := Result + ' bench';
  if WizardIsComponentSelected('test\hardware') then Result := Result + ' hardware';
  if WizardIsComponentSelected('test\computer') then Result := Result + ' computer';
  if WizardIsComponentSelected('simulation\mechanisms') then Result := Result + ' mechanisms';
  if WizardIsComponentSelected('simulation\power') then Result := Result + ' power';
  if WizardIsComponentSelected('simulation\hall') then Result := Result + ' hall';
  if WizardIsComponentSelected('simulation\cryo') then Result := Result + ' cryo';
  if WizardIsComponentSelected('simulation\drone') then Result := Result + ' drone';
  if WizardIsComponentSelected('simulation\discs') then Result := Result + ' discs';
  // modules.py: end of ticked
end;

// an offline install: the archives in a "services" folder beside the setup program
function ToolSource(Param: string): string;
begin
  Result := '';
  if FileExists(ExpandConstant('{src}\services\SHA256SUMS')) then
    Result := ' --from "' + ExpandConstant('{src}\services') + '"';
end;

// nobody is there to press a key in a silent installation
function OnTrouble(Param: string): string;
begin
  Result := ' || pause';
  if WizardSilent then
    Result := '';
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

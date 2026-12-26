{ pdp1103: a DEC PDP-11/03 emulator.

  This program parses the command line, puts the machine together, and runs it. When the
  PDP-11 halts, or Ctrl-E is pressed, the console monitor or the debugger takes over.
  Only here does the host's time matter: the machine itself counts bus cycles. }
program pdp1103;

{$mode objfpc}{$H+}

uses
  SysUtils, EmuErrors, Options, Terminals, SystemClock, Board, Machine, BootLoader, Snapshot, Monitor,
  Debugger, Panel;

const
  { Instructions between two looks at the keyboard }
  STEPS_PER_ROUND = 50000;
  DEBUG_STEPS_PER_ROUND = 1000;

  { When the PDP-11 waits and only its clocks run, a cycle lasts one microsecond, which makes
    its line clock tick 60 times a second. }
  IDLE_CYCLES_PER_MS = 1000;
  { --throttle: the same when it computes. MOV R1,R2 is 4 cycles, and a real 11/03 needs
    3.5 microseconds for it. }
  THROTTLE_ROUND_CYCLES = 5000;

type
  { Lets PDP-11 time pass no faster than real time. }
  TPacer = class
  private
    FHost: THostConsole;
    FDue: double;                 { in milliseconds, as GetTickCount64 }
  public
    constructor Create(AHost: THostConsole);
    procedure Pass(Milliseconds: double);
  end;

constructor TPacer.Create(AHost: THostConsole);
begin
  FHost := AHost;
end;

procedure TPacer.Pass(Milliseconds: double);
var
  Time, Left: double;
begin
  Time := GetTickCount64;
  if FDue < Time - 20 then        { far behind: do not try to catch up }
    FDue := Time;
  FDue := FDue + Milliseconds;
  Left := FDue - Time;
  if Left >= 1 then
    FHost.Sleep(trunc(Left));
end;

{ Run until the user quits. }
procedure RunMachine(Machine: TMachine; Host: THostConsole; Panel: TPanel;
  const Options: TOptions);
var
  Shell: TMonitor;
  Debug: TDebugger;
  Pacer: TPacer;
  StopCycle, StartCycle: int64;
  StartTime: qword;
begin
  Debug := nil;
  if Options.Debug then
  begin
    Debug := TDebugger.Create(Machine, Host);
    Shell := Debug;
  end
  else
    Shell := TMonitor.Create(Machine, Host);
  Pacer := TPacer.Create(Host);
  if Options.PowerFail >= 0 then
    Machine.Clock.Schedule(Options.PowerFail, Machine.Cpu, evPowerFail);
  if Options.PowerRestore >= 0 then
    Machine.Clock.Schedule(Options.PowerRestore, Machine.Cpu, evPowerFail);
  if not Options.MaxSpeed then
    Machine.Cpu.IdleLimit := 2 * IDLE_CYCLES_PER_MS;
  StartTime := GetTickCount64;
  Panel.Poll;
  if Panel.Halt then
    Machine.Board.State.Halted := true;
  repeat
    while not Machine.Board.State.Halted do
    begin
      StartCycle := Machine.Clock.Cycle;
      StopCycle := high(int64);
      if Panel.RealSpeed then
        StopCycle := StartCycle + THROTTLE_ROUND_CYCLES;
      if Debug = nil then
        Machine.Cpu.Run(STEPS_PER_ROUND, StopCycle)
      else if not Debug.RunSupervised(DEBUG_STEPS_PER_ROUND) then
        Machine.Board.State.Halted := true;
      if Panel.RealSpeed then
        Pacer.Pass((Machine.Clock.Cycle - StartCycle) / IDLE_CYCLES_PER_MS)
      else if Machine.Cpu.IdleCycles >= Machine.Cpu.IdleLimit then
        Pacer.Pass(Machine.Cpu.IdleCycles / IDLE_CYCLES_PER_MS);
      if Panel.RealSpeed or (Machine.Cpu.IdleCycles >= Machine.Cpu.IdleLimit) then
        Machine.Cpu.IdleCycles := 0;
      Host.Flush;
      Panel.Poll;
      Panel.Report(true);
      if Host.BreakPressed or Host.HungUp or Panel.Halt then
        Machine.Board.State.Halted := true;
    end;
    Panel.Report(false);
    if Host.HungUp or (Shell.Run = mrQuit) then
      break;
    Machine.Board.State.Halted := false;
    if Panel.Halt then
      Machine.Cpu.Step;           { P with the switch on HALT: one instruction }
  until false;
  if Debug <> nil then
    Debug.ReportPerformance((GetTickCount64 - StartTime) / 1000);
  if Options.Save <> '' then
    SaveSnapshot(Machine, Options.Save);
  Pacer.Free;
  Shell.Free;
end;

{ Without --boot: from the first drive that has a disk. An 11/03 without a boot PROM starts
  in the console monitor. }
procedure Start(Board: TSystemBoard; const Options: TOptions);
begin
  if Options.Rk <> nil then
    BootFrom(Board, 'rk')
  else if Options.Rl <> nil then
    BootFrom(Board, 'rl')
  else if (Options.Rx <> nil) and (Options.Rx[0] <> '') then
    BootFrom(Board, 'rx')
  else
    Board.State.Halted := true;
end;

{ The exit code }
function Main: integer;
var
  Options: TOptions;
  Host: THostConsole;
  Terminal: TTerminal;
  Machine: TMachine;
  Panel: TPanel;
begin
  Host := nil;
  Machine := nil;
  Result := 0;
  try
    try
      Options := ParseOptions(CommandLine);
      if Options.Help then
      begin
        write(UsageText);
        exit;
      end;
      Host := THostConsole.Create;
      case Options.Console of
        'vt52': Terminal := TVt52.Create(Host);
        'la36': Terminal := TLa36.Create(Host);
        'raw': Terminal := TRawTerminal.Create(Host);
      else
        Terminal := TTerminal.Create(Host);
      end;
      Machine := TMachine.Create(Options, Terminal);
      Panel := TPanel.Create(Machine, Options.Panel);
      Panel.RealSpeed := Options.Throttle;
      if Panel.Handle >= 0 then
        Host.ListenTo(Panel.Handle, @Panel.Poll);
      if Options.Restore <> '' then
        RestoreSnapshot(Machine, Options.Restore)
      else if Options.Boot <> '' then
        BootFrom(Machine.Board, Options.Boot)
      else if Options.BootRom = '' then
        Start(Machine.Board, Options);
      RunMachine(Machine, Host, Panel, Options);
    except
      on E: EUserError do
      begin
        if Host <> nil then
          Host.Flush;
        Note(E.Message);
        Result := 2;
      end;
      on E: Exception do
      begin
        if Host <> nil then
          Host.Flush;
        if Machine <> nil then
          Note(CrashDump(Machine, E.Message))
        else
          Note('internal error: ' + E.Message);
        Result := 1;
      end;
    end;
  finally
    Host.Free;
  end;
end;

begin
  halt(Main);
end.

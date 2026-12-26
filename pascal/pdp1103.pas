{ pdp1103: a DEC PDP-11/03 emulator.

  This program parses the command line, puts the machine together, and runs it. When the
  PDP-11 halts, or Ctrl-E is pressed, the console monitor or the debugger takes over.
  Only here does the host's time matter: the machine itself counts bus cycles. }
program pdp1103;

{$mode objfpc}{$H+}

uses
  SysUtils, EmuErrors, Options, Terminals, SystemClock, CpuState, Board, Machine, BootLoader, Snapshot,
  Monitor, Debugger, Panel;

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

  { in instructions }
  LONGEST_WAIT_LOOP = 1000;
  { After it was in such a loop. The clock may just have interrupted it. }
  WAITING_ROUNDS = 5;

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

{ Is the PDP-11 in a loop that only an interrupt can end? RT-11 waits for a key in one, and
  not with a WAIT instruction. It is such a loop if registers and memory become again what
  they were. }
function WaitsInLoop(Machine: TMachine): boolean;
var
  State: TCpuState;
  Before: array[0..7] of longint;
  Psw, i: longint;
  Ram: TWordArray;
begin
  Result := false;
  State := Machine.Board.State;
  if State.Waiting or not Machine.Clock.OnlyBackgroundEvents then
    exit;
  for i := 0 to 7 do
    Before[i] := State.R[i];
  Psw := State.Psw;
  Ram := copy(Machine.Board.Ram);
  for i := 1 to LONGEST_WAIT_LOOP do
  begin
    Machine.Cpu.Step;
    if State.Halted then
      exit;
    if (State.R[7] = Before[7]) and (State.Psw = Psw)
      and CompareMem(@State.R[0], @Before[0], sizeof(Before))
      and CompareMem(@Machine.Board.Ram[0], @Ram[0], 2 * length(Ram)) then
      exit(true);
  end;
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
  Paced: boolean;                 { does it run at the speed of the real one? }
  PacedRounds: integer;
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
  PacedRounds := 0;
  Panel.Poll;
  if Panel.Halt then
    Machine.Board.State.Halted := true;
  repeat
    while not Machine.Board.State.Halted do
    begin
      StartCycle := Machine.Clock.Cycle;
      StopCycle := high(int64);
      Paced := Panel.RealSpeed;
      if not Paced and not Options.MaxSpeed and (Debug = nil) then
      begin
        if WaitsInLoop(Machine) then
          PacedRounds := WAITING_ROUNDS
        else if PacedRounds > 0 then
          dec(PacedRounds);
        Paced := PacedRounds > 0;
      end;
      if Paced then
        StopCycle := StartCycle + THROTTLE_ROUND_CYCLES;
      if Debug = nil then
        Machine.Cpu.Run(STEPS_PER_ROUND, StopCycle)
      else if not Debug.RunSupervised(DEBUG_STEPS_PER_ROUND) then
        Machine.Board.State.Halted := true;
      if Paced then
        Pacer.Pass((Machine.Clock.Cycle - StartCycle) / IDLE_CYCLES_PER_MS)
      else if Machine.Cpu.IdleCycles >= Machine.Cpu.IdleLimit then
        Pacer.Pass(Machine.Cpu.IdleCycles / IDLE_CYCLES_PER_MS);
      if Paced or (Machine.Cpu.IdleCycles >= Machine.Cpu.IdleLimit) then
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

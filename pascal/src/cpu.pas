{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ The processor: fetch, decode and execute, operand addressing, traps and
  interrupts. The instructions are in the units CpuBase and CpuEis, which unit
  InstructionSet puts together.

  Decoding is a table with one handler for each of the 65536 opcodes. Every
  instruction costs a few bus cycles plus one for each word or byte it moves.

  An access that fails raises EBusAbort. That stops the instruction where it is;
  Run catches the exception and takes the trap that it asks for. A trap
  instruction only sets a bit in State.TrapRequests, and the most important
  request is taken when the instruction is over. }
unit Cpu;

{$mode objfpc}{$H+}{$modeswitch advancedrecords}

interface

uses SystemClock, Bus, CpuState, Board;

const
  OP_TRACE_LENGTH = 8;

type
  TCpu = class;
  TInstruction = procedure(C: TCpu);

  TCpu = class(TEventTarget)
  private
    FHandlers: array[0..65535] of TInstruction;
    FSpecificity: array[0..65535] of byte;     { number of opcode bits that Define fixed }
    FTracing: boolean;                         { T was set when the instruction started }
    FCost: longint;
    FOpTrace: array[0..OP_TRACE_LENGTH - 1] of longint;
    FOpCount: int64;
    procedure ServiceInterrupt;
    procedure TakeRequestedTrap;
    procedure EnterVector(Vector: longint);
    procedure Execute;
    procedure FinishInstruction; inline;
    procedure Wait(StopCycle: int64);
  public
    Board: TSystemBoard;
    State: TCpuState;
    Clock: TSystemClock;
    Op: longint;                 { the instruction being executed }
    OpAddress: longint;          { and its address }
    { WAIT may skip the clock to the next event. Off, it takes one cycle at a time. }
    FastWait: boolean;
    { Cycles spent waiting while nothing but clocks and the console was active.
      Run stops when there are IdleLimit of them; the caller resets the count. }
    IdleCycles: int64;
    IdleLimit: int64;

    constructor Create(ABoard: TSystemBoard);

    { Give the opcodes with (opcode and Mask) = Pattern to Handler. Where two
      definitions overlap, the one with the longer mask wins. The rest are reserved. }
    procedure Define(Pattern, Mask: longint; Handler: TInstruction);

    { Execute up to MaxSteps instructions. Stops when the CPU halts and when the
      clock reaches StopCycle. }
    procedure Run(MaxSteps: longint; StopCycle: int64);
    procedure Step;
    procedure FireEvent(Kind: TEventKind); override;

    { -- for the instructions }
    procedure RequestTrap(Request: longint); inline;
    { The address of an operand, or -1 when it is a register (mode 0). Applies
      autoincrement and autodecrement, so call it once per operand. }
    function OperandAddress(Spec: longint; IsByte: boolean): longint;
    { Read and write an operand at the address that OperandAddress gave. }
    function ReadOperand(Spec, Address: longint; IsByte: boolean): longint; inline;
    procedure WriteOperand(Spec, Address, Value: longint; IsByte: boolean); inline;
    { The same, for an instruction that reads its operand and then writes it }
    function ReadForUpdate(Spec, Address: longint; IsByte: boolean): longint; inline;
    procedure WriteUpdated(Spec, Address, Value: longint; IsByte: boolean); inline;
    procedure PushWord(Value: longint);
    function PopWord: longint;

    { The opcodes that were executed last, the newest one last }
    function RecentOp(Index: integer): longint;
    function RecentOpCount: integer;
  end;

implementation

type
  TTrapEntry = record
    Vector: longint;
    Clears: longint;       { requests that taking the trap drops }
  end;

const
  { By request bit, highest priority first }
  Traps: array[0..14] of TTrapEntry = (
    (Vector: &004; Clears: TRAP_RED or TRAP_YEL or TRAP_TRC or TRAP_ODD or TRAP_NXM),
    (Vector: &004; Clears: TRAP_ODD or TRAP_YEL or TRAP_TRC),
    (Vector: &250; Clears: TRAP_MME or TRAP_YEL or TRAP_TRC),
    (Vector: &004; Clears: TRAP_NXM or TRAP_YEL or TRAP_TRC),
    (Vector: 0;    Clears: 0),                     { not used }
    (Vector: &004; Clears: TRAP_PRV or TRAP_TRC),
    (Vector: &010; Clears: TRAP_ILL or TRAP_TRC),
    (Vector: &014; Clears: TRAP_BPT or TRAP_TRC),
    (Vector: &020; Clears: TRAP_IOT or TRAP_TRC),
    (Vector: &030; Clears: TRAP_EMT or TRAP_TRC),
    (Vector: &034; Clears: TRAP_TRAP or TRAP_TRC),
    (Vector: &014; Clears: TRAP_TRC),
    (Vector: &004; Clears: TRAP_YEL),
    (Vector: &024; Clears: TRAP_PWRFL),
    (Vector: &244; Clears: TRAP_FPE));

procedure Reserved(C: TCpu);
begin
  C.RequestTrap(TRAP_ILL);
end;

constructor TCpu.Create(ABoard: TSystemBoard);
var
  i: longint;
begin
  Board := ABoard;
  State := Board.State;
  Clock := Board.Clock;
  FastWait := true;
  IdleLimit := high(int64);
  for i := 0 to high(FHandlers) do
    FHandlers[i] := @Reserved;
end;

procedure TCpu.Define(Pattern, Mask: longint; Handler: TInstruction);
var
  i, Bits: longint;
begin
  Bits := PopCnt(longword(Mask));
  for i := 0 to high(FHandlers) do
    if (i and Mask = Pattern) and (Bits > FSpecificity[i]) then
    begin
      FHandlers[i] := Handler;
      FSpecificity[i] := Bits;
    end;
end;

{ -- running ---------------------------------------------------------------------- }

procedure TCpu.Execute;
begin
  OpAddress := State.R[PC];
  FTracing := State.Psw and PSW_T <> 0;
  FCost := 3;
  Op := Board.FetchWord(OpAddress);
  State.R[PC] := (OpAddress + 2) and &177777;
  FOpTrace[FOpCount and (OP_TRACE_LENGTH - 1)] := Op;
  inc(FOpCount);
  if Op and &070000 = &070000 then
    FCost := 5;
  FHandlers[Op](self);
end;

procedure TCpu.FinishInstruction;
begin
  if FTracing then
    RequestTrap(TRAP_TRC);
  if State.TrapRequests <> 0 then
    TakeRequestedTrap;
end;

procedure TCpu.Wait(StopCycle: int64);
var
  Target: int64;
begin
  FCost := 1;
  if State.Psw and PSW_T <> 0 then
  begin
    RequestTrap(TRAP_TRC);
    exit;
  end;
  if not FastWait or (Board.Backplane.DmaMask <> 0) then
    exit;
  Target := Clock.NextDue;
  if Target > StopCycle then
    Target := StopCycle;
  { Not more than a second's worth at a time }
  if Target - Clock.Cycle > 1000000 then
    Target := Clock.Cycle + 1000000;
  dec(Target, Clock.Cycle + Board.CyclesUsed);
  if Target > 1 then
    FCost := Target;
  if (IdleLimit <> high(int64)) and Clock.OnlyBackgroundEvents then
    inc(IdleCycles, FCost);
end;

procedure TCpu.Run(MaxSteps: longint; StopCycle: int64);
var
  Backplane: TBackplane;
begin
  Backplane := Board.Backplane;
  while (MaxSteps > 0) and not State.Halted and (Clock.Cycle < StopCycle)
    and (IdleCycles < IdleLimit) do
    try
      repeat
        dec(MaxSteps);
        Board.CyclesUsed := 0;
        { DMA steals cycles from the CPU: it goes before everything else. }
        if Backplane.DmaMask <> 0 then
          Backplane.ServiceDma;
        if State.TrapRequests <> 0 then
        begin
          FCost := 3;
          TakeRequestedTrap;
        end
        else
        begin
          if Backplane.Changed then
            Backplane.UpdateGrant;
          if Backplane.GrantLevel > State.Psw shr 5 and 7 then
          begin
            FCost := 3;
            ServiceInterrupt;
          end
          else if State.Waiting then
            Wait(StopCycle)
          else
          begin
            Execute;
            FinishInstruction;
          end;
        end;
        Clock.Advance(FCost + Board.CyclesUsed);
      until (MaxSteps <= 0) or State.Halted or (Clock.Cycle >= StopCycle)
        or (IdleCycles >= IdleLimit);
    except
      { Only Execute lets one through. }
      on E: EBusAbort do
      begin
        RequestTrap(E.Request);
        FinishInstruction;
        Clock.Advance(FCost + Board.CyclesUsed);
      end;
    end;
end;

procedure TCpu.Step;
begin
  Run(1, high(int64));
end;

procedure TCpu.FireEvent(Kind: TEventKind);
begin
  RequestTrap(TRAP_PWRFL);
end;

function TCpu.RecentOpCount: integer;
begin
  Result := OP_TRACE_LENGTH;
  if FOpCount < OP_TRACE_LENGTH then
    Result := FOpCount;
end;

function TCpu.RecentOp(Index: integer): longint;
begin
  Result := FOpTrace[(FOpCount - RecentOpCount + Index) and (OP_TRACE_LENGTH - 1)];
end;

{ -- traps and interrupts ------------------------------------------------------------ }

procedure TCpu.RequestTrap(Request: longint);
begin
  State.TrapRequests := State.TrapRequests or Request;
end;

procedure TCpu.ServiceInterrupt;
begin
  Board.Backplane.AcknowledgeGrant;
  EnterVector(Board.Backplane.GrantVector);
end;

procedure TCpu.TakeRequestedTrap;
var
  Bit: longint;
begin
  Bit := BsfDWord(State.TrapRequests);
  State.TrapRequests := State.TrapRequests and not Traps[Bit].Clears;
  EnterVector(Traps[Bit].Vector);
end;

{ When the vector cannot be read, or the stack cannot be written, the CPU halts. }
procedure TCpu.EnterVector(Vector: longint);
var
  NewPc, NewPsw, StackPointer: longint;
begin
  State.Waiting := false;
  StackPointer := State.R[SP];
  try
    NewPc := Board.ReadWord(Vector);
    NewPsw := Board.ReadWord(Vector + 2);
    Board.WriteWord((StackPointer - 2) and &177777, State.Psw);
    Board.WriteWord((StackPointer - 4) and &177777, State.R[PC]);
  except
    on EBusAbort do
    begin
      State.Halted := true;
      exit;
    end;
  end;
  State.LoadPsw(NewPsw);
  State.R[SP] := (StackPointer - 4) and &177777;
  State.R[PC] := NewPc;
end;

procedure TCpu.PushWord(Value: longint);
var
  StackPointer: longint;
begin
  StackPointer := (State.R[SP] - 2) and &177777;
  State.R[SP] := StackPointer;
  Board.WriteWord(StackPointer, Value);
end;

function TCpu.PopWord: longint;
var
  StackPointer: longint;
begin
  StackPointer := State.R[SP];
  Result := Board.ReadWord(StackPointer);
  State.R[SP] := (StackPointer + 2) and &177777;
end;

{ -- operands ------------------------------------------------------------------------- }

function TCpu.OperandAddress(Spec: longint; IsByte: boolean): longint;
var
  Reg, Delta, Index: longint;
begin
  Reg := Spec and 7;
  case Spec shr 3 of
    0:                                           { Rn: no address }
      Result := -1;
    1:                                           { (Rn) }
      Result := State.R[Reg];
    2, 3:                                        { (Rn)+ and @(Rn)+ }
      begin
        { A byte operand steps by 1, but SP and PC always stay even. }
        Delta := 2;
        if IsByte and (Spec < &26) then
          Delta := 1;
        Result := State.R[Reg];
        State.R[Reg] := (Result + Delta) and &177777;
        if Spec >= &30 then
          Result := Board.ReadWord(Result);
      end;
    4, 5:                                        { -(Rn) and @-(Rn) }
      begin
        Delta := 2;
        if IsByte and (Spec < &46) then
          Delta := 1;
        Result := (State.R[Reg] - Delta) and &177777;
        State.R[Reg] := Result;
        if Spec >= &50 then
          Result := Board.ReadWord(Result);
      end;
  else                                           { X(Rn) and @X(Rn) }
    Result := State.R[PC];
    Index := Board.FetchWord(Result);
    State.R[PC] := (Result + 2) and &177777;
    Result := (State.R[Reg] + Index) and &177777;
    if Spec >= &70 then
      Result := Board.ReadWord(Result);
  end;
end;

function TCpu.ReadOperand(Spec, Address: longint; IsByte: boolean): longint;
begin
  if Address < 0 then
  begin
    Result := State.R[Spec and 7];
    if IsByte then
      Result := Result and &377;
  end
  else if IsByte then
    Result := Board.ReadByte(Address)
  else
    Result := Board.ReadWord(Address);
end;

procedure TCpu.WriteOperand(Spec, Address, Value: longint; IsByte: boolean);
begin
  if Address < 0 then
  begin
    if IsByte then
      Value := (State.R[Spec and 7] and &177400) or Value;
    State.R[Spec and 7] := Value;
  end
  else if IsByte then
    Board.WriteByte(Address, Value)
  else
    Board.WriteWord(Address, Value);
end;

function TCpu.ReadForUpdate(Spec, Address: longint; IsByte: boolean): longint;
begin
  if Address < 0 then
  begin
    Result := State.R[Spec and 7];
    if IsByte then
      Result := Result and &377;
  end
  else if IsByte then
    Result := Board.ReadModifyByte(Address)
  else
    Result := Board.ReadModifyWord(Address);
end;

procedure TCpu.WriteUpdated(Spec, Address, Value: longint; IsByte: boolean);
begin
  if Address < 0 then
  begin
    if IsByte then
      Value := (State.R[Spec and 7] and &177400) or Value;
    State.R[Spec and 7] := Value;
  end
  else if IsByte then
    Board.WriteModifiedByte(Address, Value)
  else
    Board.WriteModifiedWord(Address, Value);
end;

end.

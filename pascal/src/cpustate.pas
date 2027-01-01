{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ The registers of the processor: everything that a snapshot has to keep. }
unit CpuState;

{$mode objfpc}{$H+}

interface

uses FloatArith, StateIO;

const
  PSW_C    = &000001;
  PSW_V    = &000002;
  PSW_Z    = &000004;
  PSW_N    = &000010;
  PSW_NZV  = PSW_N or PSW_Z or PSW_V;
  PSW_CC   = PSW_NZV or PSW_C;
  PSW_T    = &000020;       { trace trap after each instruction }
  PSW_IPL  = &000340;       { priority level }
  PSW_MASK = &000377;

  SP = 6;
  PC = 7;

type
  TCpuState = class
  public
    R: array[0..7] of longint;        { always 0..177777 }
    Psw: longint;
    TrapRequests: longint;            { TRAP_... bits, taken by TCpu }
    Halted: boolean;
    Waiting: boolean;                 { WAIT: until the next interrupt }
    Fp: TFloatUnit;
    constructor Create;
    destructor Destroy; override;
    procedure LoadPsw(Value: longint);
    procedure State(Archive: TStateArchive);
  end;

implementation

constructor TCpuState.Create;
begin
  Fp := TFloatUnit.Create(@TrapRequests);
end;

destructor TCpuState.Destroy;
begin
  Fp.Free;
  inherited;
end;

procedure TCpuState.LoadPsw(Value: longint);
begin
  Psw := Value and PSW_MASK;
end;

procedure TCpuState.State(Archive: TStateArchive);
var
  Part: TStateArchive;
begin
  Archive.Ints('R', R);
  Archive.Int('psw', Psw);
  Archive.Bool('halted', Halted);
  Archive.Bool('waiting', Waiting);
  Archive.Int('trap_requests', TrapRequests);
  Part := Archive.BeginPart('fp');
  Fp.State(Part);
  Archive.EndPart('fp', Part);
end;

end.

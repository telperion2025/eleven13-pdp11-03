{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ The line clock (LTC): one register, at 177546, <7> done, <6> interrupt enable. It ticks
  60 times a second, taking a bus cycle as a microsecond, unless the LTC switch on the
  front panel is off. }
unit Kw11;

{$mode objfpc}{$H+}

interface

uses SystemClock, Bus, StateIO;

const
  KW11L_BASE = &177546;

type
  TKw11L = class(TBusDevice)
  private
    FDone, FIe: boolean;
    FTicks: longint;
  protected
    procedure HandleEvent(Kind: TEventKind); override;
  public
    SwitchedOff: boolean;
    constructor Create(AClock: TSystemClock);
    procedure Reset; override;
    function ReadWord(Offset: longint): longint; override;
    procedure WriteWord(Offset, Value: longint); override;
    procedure WriteByte(Offset, Value: longint); override;
    procedure GetRequests(var Requests: TInterruptRequests); override;
    procedure State(Archive: TStateArchive); override;
  end;

implementation

const
  CSR_DONE = &200;
  CSR_IE   = &100;
  LEVEL    = 6;

const
  VECTOR_L    = &100;
  TICK_CYCLES = 16667;

constructor TKw11L.Create(AClock: TSystemClock);
begin
  inherited Create(AClock, 'KW11L', KW11L_BASE, 2);
  Reset;
end;

procedure TKw11L.Reset;
begin
  FDone := false;
  FIe := false;
  FClock.CancelOwnedBy(self);
  FClock.Schedule(TICK_CYCLES, self, evTick);
end;

procedure TKw11L.HandleEvent(Kind: TEventKind);
begin
  if not SwitchedOff then
  begin
    inc(FTicks);
    FDone := true;
    Rearm(VECTOR_L);           { every tick interrupts, whether done was seen or not }
  end;
  FClock.Schedule(TICK_CYCLES, self, evTick);
end;

function TKw11L.ReadWord(Offset: longint): longint;
begin
  Result := 0;
  if FDone then
    Result := CSR_DONE;
  if FIe then
    Result := Result or CSR_IE;
end;

procedure TKw11L.WriteWord(Offset, Value: longint);
begin
  FIe := Value and CSR_IE <> 0;
  if Value and CSR_DONE = 0 then
    FDone := false;
end;

procedure TKw11L.WriteByte(Offset, Value: longint);
begin
  if not odd(Offset) then
    WriteWord(0, Value);
end;

procedure TKw11L.GetRequests(var Requests: TInterruptRequests);
begin
  if FDone and FIe then
    Requests.Add(VECTOR_L, LEVEL);
end;

procedure TKw11L.State(Archive: TStateArchive);
begin
  Archive.Int('base', Base);
  Archive.Bool('done', FDone);
  Archive.Bool('ie', FIe);
  Archive.Int('ticks', FTicks);
end;

end.

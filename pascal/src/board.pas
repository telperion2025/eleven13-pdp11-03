{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ The system board: memory, the I/O page and everything that decides where an
  address goes.

  The LSI-11 has no memory management, so the CPU's addresses are physical. The I/O
  page is the top 8 KB. Devices on the Q-Bus reach memory through DmaPort, with
  18-bit addresses. Every transfer counts one bus cycle in CyclesUsed.

  When nothing answers, EBusAbort is raised. Bit 0 of a word's address is ignored,
  where other PDP-11s trap. }
unit Board;

{$mode objfpc}{$H+}

interface

uses SysUtils, SystemClock, Bus, CpuState;

const
  IOPAGE_BASE = &160000;
  IOPAGE_SIZE = &20000;
  { 173000-173777. A 512-word PROM image reaches 174777, where the RL11 lives:
    past this window an attached device wins. }
  ROM_WINDOW = &1000;
  ROM_BASE = &173000;             { the CPU starts here when the power comes on }
  { 28K words: all that the I/O page leaves room for }
  MAX_RAM_WORDS = IOPAGE_BASE div 2;

type
  TWordArray = array of word;

  TSystemBoard = class
  private
    FRamLimit: longint;                  { bytes }
    FModifyPa: longint;                  { where ReadModify read, or -1: not in RAM }
    FOwner: array[0..IOPAGE_SIZE - 1] of TBusDevice;
    FWindows: array of TBusDevice;
    function Resolve(IoAddress: longint): TBusDevice; inline;
    function RomOffset(IoAddress: longint): longint;
    function SlowReadWord(Pa: longint): longint;
    procedure SlowWriteWord(Pa, Value: longint);
    function SlowReadByte(Pa: longint): longint;
    procedure SlowWriteByte(Pa, Value: longint);
    function GetWindowCount: integer;
    function GetWindow(Index: integer): TBusDevice;
  public
    Clock: TSystemClock;
    State: TCpuState;
    Backplane: TBackplane;
    DmaPort: TDmaHost;
    Ram: TWordArray;
    Rom: TWordArray;                     { empty: no boot PROM }
    CyclesUsed: longint;                 { bus transfers in this instruction }

    { RamWords = 0: as much as the machine can have }
    constructor Create(AClock: TSystemClock; RamWords: longint = 0);
    destructor Destroy; override;

    { -- physical addresses }
    function PhysicalReadWord(Pa: longint): longint; inline;
    procedure PhysicalWriteWord(Pa, Value: longint); inline;
    function PhysicalReadByte(Pa: longint): longint; inline;
    procedure PhysicalWriteByte(Pa, Value: longint); inline;

    { -- the CPU's addresses }
    function ReadWord(Va: longint): longint;
    procedure WriteWord(Va, Value: longint);
    function ReadByte(Va: longint): longint;
    procedure WriteByte(Va, Value: longint);
    { The next word of the instruction stream }
    function FetchWord(Va: longint): longint; inline;
    { Read an operand that the instruction then writes with WriteModified }
    function ReadModifyWord(Va: longint): longint;
    function ReadModifyByte(Va: longint): longint;
    procedure WriteModifiedWord(Va, Value: longint);
    procedure WriteModifiedByte(Va, Value: longint);

    { -- the I/O page }
    procedure AttachWindow(Device: TBusDevice);
    { Attach a device's registers and plug it into the next backplane slot. }
    procedure AttachDevice(Device: TBusDevice);
    function IsAssigned(IoAddress: longint): boolean;
    property WindowCount: integer read GetWindowCount;
    property Windows[Index: integer]: TBusDevice read GetWindow;
  end;

implementation

uses EmuErrors;

type
  TDmaPort = class(TDmaHost)
  private
    FBoard: TSystemBoard;
    function Physical(Address: longint): longint;
  public
    constructor Create(ABoard: TSystemBoard);
    function ReadWord(Address: longint): longint; override;
    procedure WriteWord(Address, Value: longint); override;
    function ReadByte(Address: longint): longint; override;
    procedure WriteByte(Address, Value: longint); override;
  end;

const
  ADDRESS_MASK = &777777;         { 18 bits }

{ -- DMA ------------------------------------------------------------------------- }

constructor TDmaPort.Create(ABoard: TSystemBoard);
begin
  FBoard := ABoard;
end;

function TDmaPort.Physical(Address: longint): longint;
begin
  inc(FBoard.CyclesUsed);
  Result := Address and ADDRESS_MASK;
end;

function TDmaPort.ReadWord(Address: longint): longint;
begin
  Result := FBoard.PhysicalReadWord(Physical(Address));
end;

procedure TDmaPort.WriteWord(Address, Value: longint);
begin
  FBoard.PhysicalWriteWord(Physical(Address), Value);
end;

function TDmaPort.ReadByte(Address: longint): longint;
begin
  Result := FBoard.PhysicalReadByte(Physical(Address));
end;

procedure TDmaPort.WriteByte(Address, Value: longint);
begin
  FBoard.PhysicalWriteByte(Physical(Address), Value);
end;

{ -- TSystemBoard ------------------------------------------------------------------ }

constructor TSystemBoard.Create(AClock: TSystemClock; RamWords: longint);
begin
  Clock := AClock;
  FModifyPa := -1;
  if (RamWords = 0) or (RamWords > MAX_RAM_WORDS) then
    RamWords := MAX_RAM_WORDS;
  SetLength(Ram, RamWords);
  FRamLimit := RamWords * 2;
  Backplane := TBackplane.Create;
  State := TCpuState.Create;
  DmaPort := TDmaPort.Create(self);
  State.R[PC] := ROM_BASE;
end;

destructor TSystemBoard.Destroy;
var
  i: integer;
begin
  for i := 0 to high(FWindows) do
    FWindows[i].Free;
  DmaPort.Free;
  State.Free;
  Backplane.Free;
  inherited;
end;

function TSystemBoard.GetWindowCount: integer;
begin
  Result := length(FWindows);
end;

function TSystemBoard.GetWindow(Index: integer): TBusDevice;
begin
  Result := FWindows[Index];
end;

procedure TSystemBoard.AttachWindow(Device: TBusDevice);
var
  i, First: longint;
begin
  First := Device.Base - IOPAGE_BASE;
  for i := First to First + Device.WindowSize - 1 do
    if FOwner[i] <> nil then
      raise EUserError.CreateFmt('%s and %s have the same bus address %s',
        [Device.Name, FOwner[i].Name, OctStr(i + IOPAGE_BASE, 6)]);
  for i := First to First + Device.WindowSize - 1 do
    FOwner[i] := Device;
  SetLength(FWindows, length(FWindows) + 1);
  FWindows[high(FWindows)] := Device;
end;

procedure TSystemBoard.AttachDevice(Device: TBusDevice);
begin
  AttachWindow(Device);
  Backplane.Attach(Device);
end;

function TSystemBoard.IsAssigned(IoAddress: longint): boolean;
begin
  Result := FOwner[IoAddress - IOPAGE_BASE] <> nil;
end;

{ -- physical addresses ------------------------------------------------------------ }

function TSystemBoard.Resolve(IoAddress: longint): TBusDevice;
begin
  Result := nil;
  if IoAddress < IOPAGE_BASE + IOPAGE_SIZE then
    Result := FOwner[IoAddress - IOPAGE_BASE];
  if Result = nil then
    raise EBusAbort.Create(TRAP_NXM, CPUERR_IO_TIMEOUT);
  Backplane.Changed := true;
end;

{ Offset in the boot PROM, or -1 }
function TSystemBoard.RomOffset(IoAddress: longint): longint;
begin
  Result := IoAddress - ROM_BASE;
  if (Result < 0) or (Result >= length(Rom) * 2)
    or ((Result >= ROM_WINDOW) and IsAssigned(IoAddress)) then
    Result := -1;
end;

function TSystemBoard.SlowReadWord(Pa: longint): longint;
var
  Offset: longint;
  Device: TBusDevice;
begin
  if Pa < FRamLimit then
    exit(Ram[Pa shr 1]);
  if Pa < IOPAGE_BASE then
    raise EBusAbort.Create(TRAP_NXM, CPUERR_NXM);
  Offset := RomOffset(Pa);
  if Offset >= 0 then
    exit(Rom[Offset shr 1]);
  Device := Resolve(Pa);
  Result := Device.ReadWord(Pa - Device.Base) and &177777;
end;

procedure TSystemBoard.SlowWriteWord(Pa, Value: longint);
var
  Device: TBusDevice;
begin
  if Pa < FRamLimit then
  begin
    Ram[Pa shr 1] := Value;
    exit;
  end;
  if Pa < IOPAGE_BASE then
    raise EBusAbort.Create(TRAP_NXM, CPUERR_NXM);
  if RomOffset(Pa) >= 0 then
    exit;                                  { a PROM ignores writes }
  Device := Resolve(Pa);
  Device.WriteWord(Pa - Device.Base, Value);
end;

function TSystemBoard.SlowReadByte(Pa: longint): longint;
var
  Offset: longint;
  Device: TBusDevice;
begin
  if Pa < FRamLimit then
    exit(PByte(@Ram[0])[Pa]);
  if Pa < IOPAGE_BASE then
    raise EBusAbort.Create(TRAP_NXM, CPUERR_NXM);
  Offset := RomOffset(Pa);
  if Offset >= 0 then
    exit(PByte(@Rom[0])[Offset]);
  Device := Resolve(Pa);
  Result := Device.ReadByte(Pa - Device.Base) and &377;
end;

procedure TSystemBoard.SlowWriteByte(Pa, Value: longint);
var
  Device: TBusDevice;
begin
  if Pa < FRamLimit then
  begin
    PByte(@Ram[0])[Pa] := Value;
    exit;
  end;
  if Pa < IOPAGE_BASE then
    raise EBusAbort.Create(TRAP_NXM, CPUERR_NXM);
  if RomOffset(Pa) >= 0 then
    exit;
  Device := Resolve(Pa);
  Device.WriteByte(Pa - Device.Base, Value);
end;

{ The emulator needs a little-endian host for these, as every current one is. The
  PDP-11 keeps the low byte of a word at the even address too. }

function TSystemBoard.PhysicalReadWord(Pa: longint): longint;
begin
  if Pa < FRamLimit then
    Result := PWord(PByte(Ram) + Pa and not 1)^
  else
    Result := SlowReadWord(Pa);
end;

procedure TSystemBoard.PhysicalWriteWord(Pa, Value: longint);
begin
  if Pa < FRamLimit then
    PWord(PByte(Ram) + Pa and not 1)^ := Value
  else
    SlowWriteWord(Pa, Value);
end;

function TSystemBoard.PhysicalReadByte(Pa: longint): longint;
begin
  if Pa < FRamLimit then
    Result := PByte(Ram)[Pa]
  else
    Result := SlowReadByte(Pa);
end;

procedure TSystemBoard.PhysicalWriteByte(Pa, Value: longint);
begin
  if Pa < FRamLimit then
    PByte(Ram)[Pa] := Value
  else
    SlowWriteByte(Pa, Value);
end;

{ -- the CPU's addresses -------------------------------------------------------------- }

function TSystemBoard.FetchWord(Va: longint): longint;
begin
  Result := ReadWord(Va);
end;

function TSystemBoard.ReadWord(Va: longint): longint;
begin
  inc(CyclesUsed);
  Result := PhysicalReadWord(Va and not 1);
end;

procedure TSystemBoard.WriteWord(Va, Value: longint);
begin
  inc(CyclesUsed);
  PhysicalWriteWord(Va and not 1, Value);
end;

function TSystemBoard.ReadByte(Va: longint): longint;
begin
  inc(CyclesUsed);
  Result := PhysicalReadByte(Va);
end;

procedure TSystemBoard.WriteByte(Va, Value: longint);
begin
  inc(CyclesUsed);
  PhysicalWriteByte(Va, Value);
end;

function TSystemBoard.ReadModifyWord(Va: longint): longint;
begin
  inc(CyclesUsed);
  Va := Va and not 1;
  if Va < FRamLimit then
  begin
    FModifyPa := Va;
    Result := PWord(PByte(Ram) + Va)^;
  end
  else
  begin
    FModifyPa := -1;
    Result := SlowReadWord(Va);
  end;
end;

procedure TSystemBoard.WriteModifiedWord(Va, Value: longint);
begin
  if FModifyPa >= 0 then
  begin
    inc(CyclesUsed);
    PWord(PByte(Ram) + FModifyPa)^ := Value;
  end
  else
    WriteWord(Va, Value);
end;

function TSystemBoard.ReadModifyByte(Va: longint): longint;
begin
  inc(CyclesUsed);
  if Va < FRamLimit then
  begin
    FModifyPa := Va;
    Result := PByte(Ram)[Va];
  end
  else
  begin
    FModifyPa := -1;
    Result := SlowReadByte(Va);
  end;
end;

procedure TSystemBoard.WriteModifiedByte(Va, Value: longint);
begin
  if FModifyPa >= 0 then
  begin
    inc(CyclesUsed);
    PByte(Ram)[FModifyPa] := Value;
  end
  else
    WriteByte(Va, Value);
end;

end.

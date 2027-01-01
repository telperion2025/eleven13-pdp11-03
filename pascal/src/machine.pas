{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ Putting the PDP-11/03 together: memory, boot PROM, devices in the order of their slots,
  and what is in their drives. }
unit Machine;

{$mode objfpc}{$H+}

interface

uses SysUtils, SystemClock, Board, Cpu, Terminals, Options, DiskImages, Kw11, Rx11;

type
  TMachine = class
    Clock: TSystemClock;
    Board: TSystemBoard;
    Cpu: TCpu;
    { For the front panel }
    LineClock: TKw11L;
    Floppies: TRx11;
    Cartridges: array of TDiskImage;
    constructor Create(const Options: TOptions; Terminal: TTerminal);
  end;

implementation

uses InstructionSet, EmuErrors, Dl11, Rk11, Rl11;

const
  ROM_WORDS = 512;

function LoadRom(const Path: string): TWordArray;
var
  Data: TBytes;
  i: integer;
begin
  Data := ReadWholeFile(Path);
  if length(Data) <> 2 * ROM_WORDS then
    raise EUserError.CreateFmt('%s: a boot PROM has %d words (%d bytes), not %d bytes',
      [Path, ROM_WORDS, 2 * ROM_WORDS, length(Data)]);
  Result := nil;
  SetLength(Result, ROM_WORDS);
  for i := 0 to ROM_WORDS - 1 do
    Result[i] := Data[2 * i] or Data[2 * i + 1] shl 8;
end;

constructor TMachine.Create(const Options: TOptions; Terminal: TTerminal);
var
  RkImages, RlImages: array of TDiskImage;
  RxImages: array[0..1] of TDiskImage;
  Path: string;
  i: integer;
begin
  Clock := TSystemClock.Create;
  Board := TSystemBoard.Create(Clock, Options.Memory);
  Cpu := TCpu.Create(Board);
  DefineInstructions(Cpu);
  if Options.BootRom <> '' then
    Board.Rom := LoadRom(Options.BootRom);

  { The first image of a kind goes into drive 0, and so on. An empty name leaves a floppy
    drive empty. }
  if length(Options.Rx) > 2 then
    raise EUserError.CreateFmt('there are two floppy drives, not %d', [length(Options.Rx)]);
  for i := 0 to 1 do
  begin
    RxImages[i] := nil;
    if (i <= high(Options.Rx)) and (Options.Rx[i] <> '') then
      RxImages[i] := OpenRx01(Options.Rx[i]);
  end;
  RkImages := nil;
  for Path in Options.Rk do
    Insert(OpenRk05(Path), RkImages, length(RkImages));
  RlImages := nil;
  for Path in Options.Rl do
    Insert(OpenRl(Path), RlImages, length(RlImages));
  Cartridges := Concat(RkImages, RlImages);

  LineClock := TKw11L.Create(Clock);
  Floppies := TRx11.Create(Clock, RxImages[0], RxImages[1]);
  Board.AttachDevice(TDl11.Create(Clock, Terminal));
  Board.AttachDevice(LineClock);
  Board.AttachDevice(Floppies);
  Board.AttachDevice(TRk11.Create(Clock, Board.DmaPort, RkImages));
  if RlImages <> nil then
    Board.AttachDevice(TRl11.Create(Clock, Board.DmaPort, RlImages));
  if Options.Line2 <> '' then
    Board.AttachDevice(TDl11.Create(Clock, TDeviceTerminal.Create(Options.Line2), LINE2_BASE,
      LINE2_VECTOR));
end;

end.

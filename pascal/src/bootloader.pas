{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ --boot: what a DEC boot PROM does. Read the first block of a disk into memory
  at 0 and jump to it, with the unit number in R0 and the controller's address in R1. }
unit BootLoader;

{$mode objfpc}{$H+}

interface

uses Board;

{ Device: rx, rk or rl }
procedure BootFrom(Board: TSystemBoard; const Device: string);

implementation

uses SysUtils, Bus, CpuState, DiskImages, EmuErrors, Rx11, Rk11, Rl11;

const
  BOOT_STACK = &2000;
  BOOT_BYTES = 512;

procedure ReadDisk(Image: TDiskImage; First, Count: longint; var Data: TBytes);
var
  i: longint;
begin
  if Image = nil then
    exit;
  for i := First to First + Count - 1 do
    Insert(Image.ReadSector(i), Data, length(Data));
end;

procedure BootFrom(Board: TSystemBoard; const Device: string);
var
  Data: TBytes;
  Csr, i: longint;
  Item: TBusDevice;
begin
  Data := nil;
  Csr := 0;
  for i := 0 to Board.Backplane.Count - 1 do
  begin
    Item := Board.Backplane[i];
    Csr := Item.Base;
    if (Device = 'rx') and (Item is TRx11) then
      ReadDisk(TRx11(Item).BootImage, RX01_SECTORS_PER_TRACK, 1, Data)
    else if (Device = 'rk') and (Item is TRk11) then
    begin
      ReadDisk(TRk11(Item).BootImage, 0, 1, Data);
      inc(Csr, &12);                         { the PROM leaves the address of RKDA }
    end
    else if (Device = 'rl') and (Item is TRl11) then
      ReadDisk(TRl11(Item).BootImage, 0, 2, Data);
    if Data <> nil then
      break;
  end;
  if Data = nil then
    raise EUserError.CreateFmt('--boot %s: there is no disk', [Device]);
  for i := 0 to length(Data) div 2 - 1 do
    if i <= high(Board.Ram) then
      Board.Ram[i] := Data[2 * i] or Data[2 * i + 1] shl 8;
  Board.State.R[0] := 0;
  Board.State.R[1] := Csr;
  Board.State.R[SP] := BOOT_STACK;
  Board.State.R[PC] := 0;
  Board.State.LoadPsw(0);
end;

end.

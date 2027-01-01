{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ The front panel, and the doors of the floppy drives, when they are in a window: --panel.

  The window is at the other end of a terminal device. Both sides send lines of text.

    from the window                     to the window
      HALT 1    the switch is on HALT     RUN 1      the processor runs
      HALT 0    ... on ENABLE             RUN 0      it has halted
      LTC 1     the line clock ticks      RX0 RX1    a floppy drive was busy
      LTC 0     it does not               HD         a cartridge disk was busy
      REAL 1    about the real speed      ERROR ...  what went wrong with a floppy
      REAL 0    as fast as possible
      RX0 PATH  a floppy into drive 0 (RX1: drive 1)
      RX0       drive 0 is empty

  This is the one unit with no counterpart in eleven13. }
unit Panel;

{$mode objfpc}{$H+}

interface

uses SysUtils, Machine;

type
  TPanel = class
  private
    FHandle: longint;                    { -1: there is no window }
    FMachine: TMachine;
    FLine: string;                       { the beginning of one }
    FRunning: boolean;
    FReported: qword;                    { when the drives were last looked at }
    FAccesses: array[0..2] of longint;   { RX0, RX1 and all cartridge disks }
    procedure Send(const Text: string);
    procedure Execute(const Line: string);
    procedure ReportDrives;
  public
    Halt: boolean;                       { the HALT switch }
    RealSpeed: boolean;
    { Path = '': no panel }
    constructor Create(AMachine: TMachine; const Path: string);
    { Do what the window has asked for. }
    procedure Poll;
    { The RUN lamp, and which drives have been busy }
    procedure Report(Running: boolean);
    property Handle: longint read FHandle;
  end;

implementation

uses BaseUnix, DiskImages, EmuErrors;

const
  REPORT_MS = 80;
  DriveNames: array[0..2] of string = ('RX0', 'RX1', 'HD');

constructor TPanel.Create(AMachine: TMachine; const Path: string);
begin
  FMachine := AMachine;
  FHandle := -1;
  if Path = '' then
    exit;
  FHandle := fpOpen(Path, O_RDWR or O_NOCTTY or O_NONBLOCK);
  if FHandle < 0 then
    raise EUserError.CreateFmt('--panel: %s: %s', [Path, SysErrorMessage(fpGetErrno)]);
end;

{ When the window does not read, the line is lost. The next one will do. }
procedure TPanel.Send(const Text: string);
var
  Line: string;
begin
  Line := Text + #10;
  if FHandle >= 0 then
    fpWrite(FHandle, Line[1], length(Line));
end;

procedure TPanel.Execute(const Line: string);
var
  Name, Value: string;
  Space: integer;
  Image: TDiskImage;
begin
  Space := Pos(' ', Line + ' ');
  Name := copy(Line, 1, Space - 1);
  Value := copy(Line, Space + 1, length(Line));
  case Name of
    'HALT': Halt := Value = '1';
    'LTC': FMachine.LineClock.SwitchedOff := Value = '0';
    'REAL': RealSpeed := Value = '1';
    'RX0', 'RX1':
      try
        Image := nil;
        if (Value <> '') and not FileExists(Value) then
          raise EUserError.CreateFmt('there is no %s', [Value]);
        if Value <> '' then
          Image := OpenRx01(Value);
        FMachine.Floppies.ChangeDiskette(ord(Name[3]) - ord('0'), Image);
      except
        on E: EUserError do
          Send('ERROR ' + E.Message);
      end;
  end;
end;

procedure TPanel.Poll;
var
  Buffer: array[0..1023] of char;
  Count, i: longint;
begin
  if FHandle < 0 then
    exit;
  repeat
    Count := fpRead(FHandle, Buffer, sizeof(Buffer));
    for i := 0 to Count - 1 do
      if Buffer[i] <> #10 then
        FLine := FLine + Buffer[i]
      else
      begin
        Execute(FLine);
        FLine := '';
      end;
  until Count <= 0;
end;

procedure TPanel.ReportDrives;
var
  Now: array[0..2] of longint;
  Image: TDiskImage;
  i: integer;
begin
  for i := 0 to 1 do
  begin
    Now[i] := 0;
    Image := FMachine.Floppies.Diskette(i);
    if Image <> nil then
      Now[i] := Image.Accesses;
  end;
  Now[2] := 0;
  for Image in FMachine.Cartridges do
    inc(Now[2], Image.Accesses);
  for i := 0 to 2 do
  begin
    if Now[i] > FAccesses[i] then
      Send(DriveNames[i]);
    FAccesses[i] := Now[i];
  end;
end;

procedure TPanel.Report(Running: boolean);
begin
  if FHandle < 0 then
    exit;
  if GetTickCount64 - FReported >= REPORT_MS then
  begin
    FReported := GetTickCount64;
    ReportDrives;
  end;
  if Running <> FRunning then
  begin
    FRunning := Running;
    Send('RUN ' + IntToStr(ord(Running)));
  end;
end;

end.

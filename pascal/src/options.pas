{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ The command line. The window in pdp11/ starts the emulator with these options. }
unit Options;

{$mode objfpc}{$H+}

interface

uses SysUtils;

type
  TOptions = record
    Memory: longint;                         { words; 0: as much as there can be }
    Rx, Rk, Rl: TStringArray;
    Console, Line2, Panel: string;
    Boot, BootRom: string;                   { Boot = '': whatever has a disk in it }
    Throttle, MaxSpeed, Debug: boolean;
    Save, Restore: string;
    PowerFail, PowerRestore: int64;          { bus cycles; -1: never }
    Help: boolean;
  end;

const
  UsageText =
    'usage: pdp1103 [options]'#10#10
  + 'Disks (repeat an option for more drives; a missing file is created):'#10
  + '  --rx IMAGE           RX01 floppy; the first one goes into drive 0. "" leaves it empty'#10
  + '  --rk IMAGE           RK05 cartridge'#10
  + '  --rl IMAGE           RL01 or RL02 cartridge'#10#10
  + 'Starting:'#10
  + '  --boot DEVICE        boot from rx, rk or rl (default: the first of rk, rl and rx'#10
  + '                       that has a disk; without one the console monitor starts)'#10
  + '  --bootrom FILE       boot PROM image, 512 words; it starts at 173000'#10
  + '  --memory OCTAL       memory size in words (default 70000: 56 KB)'#10
  + '  --console TERMINAL   vt100 (default), vt52, la36, or raw (for a terminal with a'#10
  + '                       window of its own)'#10
  + '  --line2 DEVICE       a second serial line at 176500, vector 300, to a terminal device'#10
  + '  --panel DEVICE       the front panel''s switches and lamps, for a window'#10#10
  + 'Speed:'#10
  + '  (default)            as fast as possible, but idle time passes in real time'#10
  + '  --maxspeed           as fast as possible, also when the PDP-11 waits'#10
  + '  --throttle           about as fast as a real 11/03'#10#10
  + 'Debugging and snapshots:'#10
  + '  --debug              breakpoints, single steps and more when the CPU halts'#10
  + '  --save FILE          write a snapshot when the emulator ends'#10
  + '  --restore FILE       go on from a snapshot'#10
  + '  --powerfail[=OCTAL]  power-fail trap after so many cycles (default 100000)'#10
  + '  --powerrestore[=OCTAL]  the same for power coming back (default 200000)'#10#10
  + 'Ctrl-E stops the PDP-11 and gives the console monitor''s @ prompt. There, P goes'#10
  + 'on, and Q ends the emulator.'#10;

{ Raises EUserError. }
function ParseOptions(const Arguments: TStringArray): TOptions;
{ Arguments of this program }
function CommandLine: TStringArray;
{ An octal number, with or without 0o. False: it is not one. }
function TryOctal(const Text: string; out Value: int64): boolean;

implementation

uses EmuErrors, Board;

function TryOctal(const Text: string; out Value: int64): boolean;
var
  Digits: string;
  c: char;
begin
  Value := 0;
  Digits := LowerCase(Trim(Text));
  if copy(Digits, 1, 2) = '0o' then
    Delete(Digits, 1, 2);
  Result := (Digits <> '') and (length(Digits) <= 20);
  for c in Digits do
    if c in ['0'..'7'] then
      Value := Value * 8 + ord(c) - ord('0')
    else
      exit(false);
end;

function CommandLine: TStringArray;
var
  i: integer;
begin
  Result := nil;
  SetLength(Result, ParamCount);
  for i := 1 to ParamCount do
    Result[i - 1] := ParamStr(i);
end;

function ParseOptions(const Arguments: TStringArray): TOptions;
var
  Next: integer;
  Name, Value: string;
  HasValue: boolean;

  procedure TakeValue;
  begin
    if HasValue then
      exit;
    if (Next > high(Arguments)) or (copy(Arguments[Next], 1, 2) = '--') then
      raise EUserError.CreateFmt('%s needs a value', [Name]);
    Value := Arguments[Next];
    inc(Next);
  end;

  function Text: string;
  begin
    TakeValue;
    Result := Value;
  end;

  procedure Append(var List: TStringArray);
  begin
    TakeValue;
    Insert(Value, List, length(List));
  end;

  function Octal: int64;
  begin
    TakeValue;
    if not TryOctal(Value, Result) then
      raise EUserError.CreateFmt('%s: %s is not an octal number', [Name, Value]);
  end;

  function OneOf(const Choices: string): string;
  begin
    TakeValue;
    if (Value = '') or (Pos(' ' + Value + ' ', ' ' + Choices + ' ') = 0) then
      raise EUserError.CreateFmt('%s: choose one of %s, not "%s"', [Name, Choices, Value]);
    Result := Value;
  end;

  function OptionalOctal(Default: int64): int64;
  begin
    if HasValue or ((Next <= high(Arguments)) and (copy(Arguments[Next], 1, 1) <> '-')) then
      Result := Octal
    else
      Result := Default;
  end;

begin
  Result := default(TOptions);
  Result.Console := 'vt100';
  Result.PowerFail := -1;
  Result.PowerRestore := -1;
  Next := 0;
  while Next <= high(Arguments) do
  begin
    Name := Arguments[Next];
    inc(Next);
    Value := '';
    HasValue := (copy(Name, 1, 2) = '--') and (Pos('=', Name) > 0);
    if HasValue then
    begin
      Value := copy(Name, Pos('=', Name) + 1, length(Name));
      Name := copy(Name, 1, Pos('=', Name) - 1);
    end;
    case Name of
      '--memory':
        begin
          Result.Memory := Octal;
          if (Result.Memory <= 0) or (Result.Memory > MAX_RAM_WORDS) then
            raise EUserError.Create('--memory: between 1 and 70000 words (octal)');
        end;
      '--rx': Append(Result.Rx);
      '--rk': Append(Result.Rk);
      '--rl': Append(Result.Rl);
      '--console': Result.Console := OneOf('vt100 vt52 la36 raw');
      '--line2': Result.Line2 := Text;
      '--panel': Result.Panel := Text;
      '--boot': Result.Boot := OneOf('rx rk rl');
      '--bootrom': Result.BootRom := Text;
      '--save': Result.Save := Text;
      '--restore': Result.Restore := Text;
      '--powerfail': Result.PowerFail := OptionalOctal(&100000);
      '--powerrestore': Result.PowerRestore := OptionalOctal(&200000);
      '--throttle', '--maxspeed', '--debug', '--help', '-h':
        begin
          if HasValue then
            raise EUserError.CreateFmt('%s takes no value', [Name]);
          case Name of
            '--throttle': Result.Throttle := true;
            '--maxspeed': Result.MaxSpeed := true;
            '--debug': Result.Debug := true;
          else
            Result.Help := true;
          end;
        end;
    else
      raise EUserError.CreateFmt('%s: there is no such option. --help lists them', [Name]);
    end;
  end;
end;

end.

{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ The files that hold floppies and cartridge disks.

  Disk images are raw sectors without a header, as SIMH uses them. Sectors are
  read from the file and written to it one at a time. A file that is shorter
  than the disk reads as zeros past its end. }
unit DiskImages;

{$mode objfpc}{$H+}

interface

uses SysUtils;

const
  RK05_SECTOR            = 512;
  RK05_CYLINDERS         = 203;
  RK05_SURFACES          = 2;
  RK05_SECTORS_PER_TRACK = 12;
  RK05_SECTORS           = RK05_CYLINDERS * RK05_SURFACES * RK05_SECTORS_PER_TRACK;
  RK05_SECTORS_OLD       = 4879;      { written by early versions of eleven13 }

  RX01_SECTOR            = 128;
  RX01_TRACKS            = 77;
  RX01_SECTORS_PER_TRACK = 26;
  RX01_SECTORS           = RX01_TRACKS * RX01_SECTORS_PER_TRACK;

  RL_SECTOR              = 256;
  RL_SECTORS_PER_TRACK   = 40;
  RL_SURFACES            = 2;
  RL01_SECTORS           = 256 * RL_SURFACES * RL_SECTORS_PER_TRACK;
  RL02_SECTORS           = 512 * RL_SURFACES * RL_SECTORS_PER_TRACK;

type
  TDiskImage = class
  private
    FHandle: THandle;
    FReadOnly: boolean;
    { Sectors that differ from the file. With a read-only file, everything that was
      written. Otherwise only a bad sector file that is not on the disk yet. }
    FInMemory: array of TBytes;
    FMemoryUsed: boolean;
    procedure Keep(Sector: longint; const Data: TBytes);
    procedure WriteToFile(Sector: longint; const Data: TBytes);
    procedure WriteKept;
  public
    Path: string;
    SectorSize, SectorCount: longint;
    Accesses: longint;                        { sectors read and written, for the panel }
    { Opens the file, or creates a blank disk when there is none. MayBeShort: a file
      that ends early is accepted if it holds whole sectors. }
    constructor Create(const APath: string; ASectorSize, ASectorCount: longint;
      MayBeShort: boolean);
    destructor Destroy; override;
    function ReadSector(Sector: longint): TBytes;
    procedure WriteSector(Sector: longint; const Data: TBytes);
    { "path - n sectors x n bytes", for the debugger }
    function Description: string;
    { RL and RP packs came from the factory with a list of their bad sectors on the
      last track. Operating systems read it when they initialise a pack, and take
      zeros to mean that dozens of sectors are bad. This puts an empty list there
      when the last track is blank. }
    procedure AddBadSectorFile(SectorsPerTrack: longint);
  end;

{ A missing file becomes a blank disk. }
function OpenRx01(const Path: string): TDiskImage;
function OpenRk05(const Path: string): TDiskImage;
function OpenRl(const Path: string): TDiskImage;

function ReadWholeFile(const Path: string): TBytes;

implementation

uses Math, EmuErrors;

const
  TAP_END_OF_MEDIUM = $FFFFFFFF;
  TAP_ERASE_GAP     = $FFFFFFFE;
  TAP_ERROR_FLAG    = $80000000;      { the record was read with an error }

function SizeOfFile(const Path: string): int64;
var
  Handle: THandle;
begin
  Handle := FileOpen(Path, fmOpenRead or fmShareDenyNone);
  if Handle = THandle(-1) then
    raise EUserError.CreateFmt('cannot open %s: %s', [Path, SysErrorMessage(GetLastOSError)]);
  Result := FileSeek(Handle, int64(0), fsFromEnd);
  FileClose(Handle);
end;

{ 0 for a file that does not exist }
function ExistingSize(const Path: string): int64;
begin
  Result := 0;
  if FileExists(Path) then
    Result := SizeOfFile(Path);
end;

function ReadWholeFile(const Path: string): TBytes;
var
  Handle: THandle;
  Done, Count: longint;
begin
  Result := nil;
  Handle := FileOpen(Path, fmOpenRead or fmShareDenyNone);
  if Handle = THandle(-1) then
    raise EUserError.CreateFmt('cannot open %s: %s', [Path, SysErrorMessage(GetLastOSError)]);
  try
    SetLength(Result, FileSeek(Handle, int64(0), fsFromEnd));
    FileSeek(Handle, int64(0), fsFromBeginning);
    Done := 0;
    while Done < length(Result) do
    begin
      Count := FileRead(Handle, Result[Done], length(Result) - Done);
      if Count <= 0 then
        raise EUserError.CreateFmt('cannot read %s', [Path]);
      inc(Done, Count);
    end;
  finally
    FileClose(Handle);
  end;
end;

{ -- disks -------------------------------------------------------------------------- }

constructor TDiskImage.Create(const APath: string; ASectorSize, ASectorCount: longint;
  MayBeShort: boolean);
var
  Size, FullSize: int64;
begin
  Path := APath;
  SectorSize := ASectorSize;
  SectorCount := ASectorCount;
  FullSize := int64(SectorSize) * SectorCount;
  FHandle := THandle(-1);
  if not FileExists(Path) then
  begin
    FHandle := FileCreate(Path);
    if (FHandle = THandle(-1)) or not FileTruncate(FHandle, FullSize) then
      raise EUserError.CreateFmt('cannot create %s: %s', [Path, SysErrorMessage(GetLastOSError)]);
    FileClose(FHandle);
    Note(Format('%s is a new, blank disk of %d bytes', [Path, FullSize]));
  end;
  FHandle := FileOpen(Path, fmOpenReadWrite or fmShareDenyNone);
  if FHandle = THandle(-1) then
  begin
    FHandle := FileOpen(Path, fmOpenRead or fmShareDenyNone);
    FReadOnly := true;
  end;
  if FHandle = THandle(-1) then
    raise EUserError.CreateFmt('cannot open %s: %s', [Path, SysErrorMessage(GetLastOSError)]);
  if FReadOnly then
    Note(Format('%s is read-only: whatever is written to this disk is lost at the end', [Path]));
  Size := FileSeek(FHandle, int64(0), fsFromEnd);
  if (Size <> FullSize)
    and not (MayBeShort and (Size < FullSize) and (Size mod SectorSize = 0)) then
    raise EUserError.CreateFmt('%s: expected %d bytes (%d x %d), got %d. Is it another kind of disk?',
      [Path, FullSize, SectorCount, SectorSize, Size]);
end;

destructor TDiskImage.Destroy;
begin
  if FHandle <> THandle(-1) then
    FileClose(FHandle);
  inherited;
end;

procedure TDiskImage.Keep(Sector: longint; const Data: TBytes);
begin
  if FInMemory = nil then
    SetLength(FInMemory, SectorCount);
  FInMemory[Sector] := copy(Data);
  FMemoryUsed := true;
end;

function TDiskImage.ReadSector(Sector: longint): TBytes;
begin
  if (Sector < 0) or (Sector >= SectorCount) then
    raise EEmulationError.CreateFmt('%s: there is no sector %d', [Path, Sector]);
  inc(Accesses);
  if FMemoryUsed and (FInMemory[Sector] <> nil) then
    exit(copy(FInMemory[Sector]));
  Result := nil;
  SetLength(Result, SectorSize);             { zeros }
  FileSeek(FHandle, int64(Sector) * SectorSize, fsFromBeginning);
  if FileRead(FHandle, Result[0], SectorSize) < 0 then
    raise EUserError.CreateFmt('cannot read %s: %s', [Path, SysErrorMessage(GetLastOSError)]);
end;

procedure TDiskImage.WriteToFile(Sector: longint; const Data: TBytes);
begin
  FileSeek(FHandle, int64(Sector) * SectorSize, fsFromBeginning);
  if FileWrite(FHandle, Data[0], SectorSize) <> SectorSize then
    raise EUserError.CreateFmt('cannot write to %s: %s', [Path, SysErrorMessage(GetLastOSError)]);
end;

procedure TDiskImage.WriteKept;
var
  i: longint;
begin
  FMemoryUsed := false;
  for i := 0 to SectorCount - 1 do
    if FInMemory[i] <> nil then
      WriteToFile(i, FInMemory[i]);
  FInMemory := nil;
end;

procedure TDiskImage.WriteSector(Sector: longint; const Data: TBytes);
begin
  if (Sector < 0) or (Sector >= SectorCount) then
    raise EEmulationError.CreateFmt('%s: there is no sector %d', [Path, Sector]);
  inc(Accesses);
  if FReadOnly then
    Keep(Sector, Data)
  else
  begin
    if FMemoryUsed then
      WriteKept;
    WriteToFile(Sector, Data);
  end;
end;

function TDiskImage.Description: string;
begin
  Result := Format('%s - %d sectors x %d bytes', [Path, SectorCount, SectorSize]);
end;

procedure TDiskImage.AddBadSectorFile(SectorsPerTrack: longint);
var
  First, i, j: longint;
  Data: TBytes;
begin
  First := SectorCount - SectorsPerTrack;
  for i := First to SectorCount - 1 do
  begin
    Data := ReadSector(i);
    for j := 0 to high(Data) do
      if Data[j] <> 0 then
        exit;
  end;
  { The pack's serial number, two words of zero, and all ones for "no more" }
  FillChar(Data[0], length(Data), $FF);
  PWord(Data)[0] := &12345;
  PWord(Data)[1] := &12345;
  PWord(Data)[2] := 0;
  PWord(Data)[3] := 0;
  for i := First to First + 9 do
    Keep(i, Data);
end;

function OpenRx01(const Path: string): TDiskImage;
begin
  Result := TDiskImage.Create(Path, RX01_SECTOR, RX01_SECTORS, false);
end;

function OpenRk05(const Path: string): TDiskImage;
begin
  if ExistingSize(Path) = RK05_SECTOR * RK05_SECTORS_OLD then
    Result := TDiskImage.Create(Path, RK05_SECTOR, RK05_SECTORS_OLD, false)
  else
    Result := TDiskImage.Create(Path, RK05_SECTOR, RK05_SECTORS, true);
end;

function OpenRl(const Path: string): TDiskImage;
var
  Size: int64;
  Sectors: longint;
begin
  Size := ExistingSize(Path);
  if (Size mod RL_SECTOR <> 0) or (Size > RL_SECTOR * RL02_SECTORS) then
    raise EUserError.CreateFmt('%s: %d bytes is not an RL01 or RL02 disk (an RL01 has %d, an '
      + 'RL02 up to %d, in sectors of 256)', [Path, Size, RL_SECTOR * RL01_SECTORS,
      RL_SECTOR * RL02_SECTORS]);
  Sectors := RL02_SECTORS;
  if Size = RL_SECTOR * RL01_SECTORS then
    Sectors := RL01_SECTORS;
  Result := TDiskImage.Create(Path, RL_SECTOR, Sectors, true);
  Result.AddBadSectorFile(RL_SECTORS_PER_TRACK);
end;

end.

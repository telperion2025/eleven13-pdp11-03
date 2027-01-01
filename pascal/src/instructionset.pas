{ Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE. }
{ All the instructions of the LSI-11: the basic ones, MTPS and MFPS, and those of the
  KEV11 option (EIS and FIS), which is fitted. }
unit InstructionSet;

{$mode objfpc}{$H+}

interface

uses Cpu;

procedure DefineInstructions(C: TCpu);

implementation

uses CpuBase, CpuEis;

procedure DefineInstructions(C: TCpu);
begin
  DefineBaseInstructions(C);
  DefineEisInstructions(C);
end;

end.

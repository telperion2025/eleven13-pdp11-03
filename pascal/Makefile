# The emulator itself. It needs only the compiler: fpc 3.2 or later.

FPC ?= fpc
FLAGS = -Fusrc -vw -l-
UNITS = $(wildcard src/*.pas)

.PHONY: all test-tools clean

all: build/pdp1103

build/pdp1103: pdp1103.pas $(UNITS)
	mkdir -p build/release
	$(FPC) $(FLAGS) -O3 -FUbuild/release -o$@ pdp1103.pas

# With range and overflow checks, for pdp11/tests/test_same_as_eleven13.py
test-tools: build/lockstep build/pdp1103-checked

build/pdp1103-checked: pdp1103.pas $(UNITS)
	mkdir -p build/checked
	$(FPC) $(FLAGS) -O1 -Cr -Co -gl -FUbuild/checked -o$@ pdp1103.pas

build/lockstep: tests/lockstep.pas $(UNITS)
	mkdir -p build/checked
	$(FPC) $(FLAGS) -O1 -Cr -Co -gl -FUbuild/checked -o$@ tests/lockstep.pas

clean:
	rm -rf build

# Film kit: build and run the module tests, and build a film.
#
#   make test                      build and run every test in kit/tests
#   make film NAME=event-horizon   build films/event-horizon/film.cpp into build/event-horizon
#
# Films and tests are built with -ffp-contract=off so that g++ and clang, with or without wider
# instruction sets, produce the same numbers (see research/11-performance-and-gpu-paths.md). Two
# tests compare for equality, and fail without it where the compiler may use fused multiply-add.

CXX ?= g++
CXXFLAGS ?= -std=c++17 -O2 -ffp-contract=off -Wall -Wextra -pthread
FILMFLAGS ?= -std=c++17 -O3 -march=native -ffp-contract=off -pthread
TESTS := $(patsubst kit/tests/%.cpp,build/tests/%,$(wildcard kit/tests/*_test.cpp))

.PHONY: test film revisions clean

test: $(TESTS)
	@fail=0; for t in $(TESTS); do \
	  if (cd .. && films/$$t > films/$$t.log 2>&1); then echo "ok    $$t"; \
	  else echo "FAIL  $$t (see films/$$t.log)"; fail=1; fi; done; exit $$fail

build/tests/%: kit/tests/%.cpp $(wildcard kit/*.h) Makefile
	@mkdir -p build/tests
	$(CXX) $(CXXFLAGS) -I. $< -o $@

# Whether the kit and every film are the sources their REVISION files were written for, and if
# not, what to decide and which line to record (kit/tests/revision_test.cpp).
revisions: build/tests/revision_test
	@cd .. && films/build/tests/revision_test

film:
	@test -n "$(NAME)" || { echo "usage: make film NAME=<folder>"; exit 2; }
	@mkdir -p build
	$(CXX) $(FILMFLAGS) -I. $(NAME)/film.cpp -o build/$(NAME)

clean:
	rm -rf build

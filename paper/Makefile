# Build the internal preprint: `make -C paper`.
#
# Uses latexmk when it is on PATH; otherwise the tectonic binary in the repo's git-ignored .tools/ directory
# (tectonic 0.17.0, x86_64-unknown-linux-musl, from the project's GitHub releases). Tectonic fetches the TeX files it
# needs into its own user cache on first run.
#
#   make          regenerate numbers.tex from results/**/*.json, list hand-typed numbers (report only), rebuild main.pdf
#                 (always: main.pdf is tracked, so file times cannot be trusted), then check the log
#   make strict   regenerate numbers.tex, then fail on any hand-typed percentage or dollar amount (the public build)
#   make numbers  regenerate numbers.tex only
#   make check    fail unless main.log exists and reports no undefined reference or citation
#   make clean    remove build by-products (keeps main.pdf)

TECTONIC := $(abspath $(CURDIR)/../.tools/tectonic)
LATEXMK  := $(shell command -v latexmk 2>/dev/null)

REPO     := $(abspath $(CURDIR)/..)
PYTHON   := $(shell if test -x "$(REPO)/.venv/bin/python"; then echo "$(REPO)/.venv/bin/python"; else echo python3; fi)

.PHONY: all pdf check clean numbers strict
.DEFAULT_GOAL := all

numbers:
	$(PYTHON) "$(REPO)/scripts/make_numbers.py"

strict: numbers
	$(PYTHON) "$(REPO)/scripts/check_numbers.py" --strict

all: numbers
	$(PYTHON) "$(REPO)/scripts/check_numbers.py"
	@$(MAKE) --no-print-directory pdf
	@$(MAKE) --no-print-directory check

pdf: numbers
	rm -f main.log
ifneq ($(LATEXMK),)
	$(LATEXMK) -g -pdf -interaction=nonstopmode -halt-on-error main.tex
else
	@test -x "$(TECTONIC)" || { echo "neither latexmk on PATH nor $(TECTONIC) found" >&2; exit 2; }
	"$(TECTONIC)" --keep-logs main.tex
endif

check:
	@test -f main.log || { echo "main.log is missing: build first (make pdf)" >&2; exit 1; }
	@if grep -E "undefined (reference|citation)|Citation .* undefined|Reference .* undefined|There were undefined" main.log; then \
	  echo "main.log reports undefined references or citations" >&2; exit 1; \
	else echo "main.log: no undefined references or citations"; fi

clean:
	rm -f main.aux main.log main.bbl main.blg main.out main.toc main.fls main.fdb_latexmk main.synctex.gz

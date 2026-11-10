# Build the internal preprint: `make -C paper`.
#
# Uses latexmk when it is on PATH; otherwise the tectonic binary in the repo's git-ignored .tools/ directory
# (tectonic 0.17.0, x86_64-unknown-linux-musl, from the project's GitHub releases). Tectonic fetches the TeX files it
# needs into its own user cache on first run.
#
#   make          build main.pdf, then fail if the log reports an undefined reference or citation
#   make check    only the log check
#   make clean    remove build by-products (keeps main.pdf)

TECTONIC := $(abspath $(CURDIR)/../.tools/tectonic)
LATEXMK  := $(shell command -v latexmk 2>/dev/null)
SOURCES  := main.tex refs.bib $(wildcard sections/*.tex)

.PHONY: all check clean

all: main.pdf check

main.pdf: $(SOURCES)
ifneq ($(LATEXMK),)
	$(LATEXMK) -pdf -interaction=nonstopmode -halt-on-error main.tex
else
	@test -x "$(TECTONIC)" || { echo "neither latexmk on PATH nor $(TECTONIC) found" >&2; exit 2; }
	"$(TECTONIC)" --keep-logs main.tex
endif

check: main.pdf
	@if grep -E "undefined (reference|citation)|Citation .* undefined|Reference .* undefined|There were undefined" main.log; then \
	  echo "main.log reports undefined references or citations" >&2; exit 1; \
	else echo "main.log: no undefined references or citations"; fi

clean:
	rm -f main.aux main.log main.bbl main.blg main.out main.toc main.fls main.fdb_latexmk main.synctex.gz

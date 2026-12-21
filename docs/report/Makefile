PANDOC ?= pandoc
BUILD := build
PDF := $(BUILD)/VatioLens-Technical-Report.pdf
SOURCES := metadata.yaml report.md style.tex ../../assets/branding/vatiolens-logo.png ../../assets/branding/vatiolens-header.png
REVISION ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo uncommitted)
CONTAINER_ENGINE ?= podman
CONTAINER_IMAGE ?= localhost/vatiolens-report:bookworm

ifeq ($(notdir $(CONTAINER_ENGINE)),podman)
CONTAINER_USERNS := --userns=host
CONTAINER_USER := 0:0
else
CONTAINER_USER := $(shell id -u):$(shell id -g)
endif

.PHONY: all clean container container-image
all: $(PDF)

$(PDF): $(SOURCES)
	mkdir -p $(BUILD)
	$(PANDOC) --standalone --toc --number-sections --pdf-engine=xelatex --metadata-file=metadata.yaml --include-in-header=style.tex --metadata=revision:$(REVISION) --metadata=author:"Revision $(REVISION)" report.md -o $@

container-image:
	$(CONTAINER_ENGINE) build -t $(CONTAINER_IMAGE) -f Dockerfile .

container: container-image
	mkdir -p $(BUILD)
	$(CONTAINER_ENGINE) run --rm --network=none $(CONTAINER_USERNS) --user "$(CONTAINER_USER)" -e HOME=/tmp -v "$(CURDIR):/work:ro" -v "$(abspath ../../assets):/assets:ro" -v "$(CURDIR)/$(BUILD):/work/$(BUILD):rw" -w /work $(CONTAINER_IMAGE) make -B all REVISION=$(REVISION)

clean:
	rm -rf $(BUILD)

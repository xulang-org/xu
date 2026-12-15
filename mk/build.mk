# Product sibling tools build rules (core $(XU) self-host rule stays in top-level Makefile).

PHONE_XU   := $(wildcard src/cmd/phone/*.xu)
DESKTOP_XU := $(wildcard src/cmd/desktop/*.xu)
DOCTOR_XU  := $(wildcard src/cmd/doctor/*.xu)
FMT_XU     := $(wildcard src/cmd/fmt/*.xu)
MAP_XU     := $(wildcard src/cmd/map/*.xu)
DOC_XU     := $(wildcard src/cmd/doc/*.xu)
UPDATE_XU  := $(wildcard src/cmd/update/*.xu)
SETUP_XU   := $(wildcard src/cmd/setup/*.xu)
LSP_XU     := $(wildcard src/cmd/lsp/*.xu)
NATIVE_XU  := $(wildcard src/cmd/native/*.xu)
XACP_XU    := $(wildcard src/cmd/xacp/*.xu)
XU_PHONE   := $(BIN)/xu-phone$(EXE_SUFFIX)
XU_DESKTOP := $(BIN)/xu-desktop$(EXE_SUFFIX)
XU_DOCTOR  := $(BIN)/xu-doctor$(EXE_SUFFIX)
XU_FMT     := $(BIN)/xu-fmt$(EXE_SUFFIX)
XU_MAP     := $(BIN)/xu-map$(EXE_SUFFIX)
XU_DOC     := $(BIN)/xu-doc$(EXE_SUFFIX)
XU_UPDATE  := $(BIN)/xu-update$(EXE_SUFFIX)
XU_SETUP   := $(BIN)/xu-setup$(EXE_SUFFIX)
XU_LSP     := $(BIN)/xu-lsp$(EXE_SUFFIX)
XU_NATIVE  := $(BIN)/xu-native$(EXE_SUFFIX)
XU_XACP    := $(BIN)/xu-xacp$(EXE_SUFFIX)

xu: $(XU) tools
ifneq ($(strip $(BUMP)),)
	$(PYTHON) scripts/module_versions.py --check-release
	$(PYTHON) scripts/check_release_identity.py --require-cli --xu "$(XU)"
endif

module-path-check:
	$(PYTHON) scripts/check_module_paths.py

$(XU): | module-path-check

ifneq ($(strip $(BUMP)),)
# A single prerequisite runs once under make -j and forces a rebuild after
# all release manifests have been synchronized.
$(XU): release-version-prepare
endif

# Explicit product-lane name. This target is intentionally separate from
# other checks: it resolves a hosted product seed.
product-selfhost: $(XU)
	@echo "product-selfhost: hosted product lane (Gen2==Gen3, or Gen3==Gen4 after a warm-up transition)"

# Historical callers used `make selfhost`; keep that spelling but make its
# product-only semantics explicit instead of silently routing to the primer.
selfhost: product-selfhost

# Cross product xu for hosted --target names. `make xu` already does this
# after the confirmed product; this target rebuilds only the platform copies.
xu-platform: $(XU)
	./scripts/build_platform_xu.sh $(XU) $(BIN)/platform

tools: xu-doctor xu-desktop xu-phone xu-fmt xu-map xu-doc xu-setup xu-update xu-lsp xu-native xu-xacp

xu-phone: $(XU_PHONE)
xu-desktop: $(XU_DESKTOP)
xu-doctor: $(XU_DOCTOR)
xu-fmt: $(XU_FMT)
xu-map: $(XU_MAP)
xu-doc: $(XU_DOC)
xu-update: $(XU_UPDATE)
xu-setup: $(XU_SETUP)
xu-lsp: $(XU_LSP)
xu-native: $(XU_NATIVE)
xu-xacp: $(XU_XACP)

$(BIN):
	mkdir -p $(BIN)

# Product sibling tools (compiled by product xu; not in GEN1 selfhost list).
# Product tools: default name has no extension (Windows .exe).
define build_product_tool
	./scripts/build_product_tools.sh "$(XU)" "$(BIN)" "$(1)"
endef

$(XU_DOCTOR): $(XU) src/cmd/doctor/xu.xun $(DOCTOR_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-doctor)

$(XU_PHONE): $(XU) src/cmd/phone/xu.xun $(PHONE_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-phone)

$(XU_DESKTOP): $(XU) $(XU_DOCTOR) src/cmd/desktop/xu.xun $(DESKTOP_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-desktop)

$(XU_FMT): $(XU) src/cmd/fmt/xu.xun $(FMT_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-fmt)

$(XU_MAP): $(XU) src/cmd/map/xu.xun $(MAP_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-map)

$(XU_DOC): $(XU) src/cmd/doc/xu.xun $(DOC_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-doc)

$(XU_UPDATE): $(XU) src/cmd/update/xu.xun $(UPDATE_XU) $(XU_SOURCE_XU) | $(BIN)
	$(call build_product_tool,xu-update)

$(XU_SETUP): $(XU) src/cmd/setup/xu.xun $(SETUP_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-setup)

$(XU_LSP): $(XU) src/cmd/lsp/xu.xun $(LSP_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-lsp)

$(XU_NATIVE): $(XU) src/cmd/native/xu.xun $(NATIVE_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-native)

$(XU_XACP): $(XU) src/cmd/xacp/xu.xun $(XACP_XU) $(XU_PKG_XU) | $(BIN)
	$(call build_product_tool,xu-xacp)

warm-prebuilt-cache: $(XU)
	@rm -rf "$(BIN)/.xu_prebuilt"
	@tmp_dir=$$(mktemp -d "$${TMPDIR:-/tmp}/xu_warm.XXXXXX"); \
	printf '@main\n\nfn main() int {\n    println(args().len)\n    << 0\n}\n' > "$$tmp_dir/main.xu"; \
	env -u XU_ROOT -u XU_STDLIB_ROOT -u XUPATH XU_NO_PREBUILT_CACHE=1 XU_CACHE="$(CURDIR)/$(BIN)/.xu_prebuilt" "$(CURDIR)/$(XU)" build "$$tmp_dir/main.xu" -o "$$tmp_dir/warm_bin"; \
	rc=$$?; rm -rf "$$tmp_dir"; exit $$rc

clean:
	rm -rf $(BIN)
	rm -f hello a.out hello.exe

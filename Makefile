PYTHON ?= python3
JOBS ?= 10
CLANG_FORMAT ?= clang-format-21
export PYTHON JOBS
export BASE_PACKAGE WINDOWS_LLVM_SOURCE
export SDK_BUNDLE SDK_INPUTS SDK_SOURCE
BUILD_COMMON_PYTHON := $(abspath build-common/python)
export PYTHONPATH := $(BUILD_COMMON_PYTHON)$(if $(PYTHONPATH),:$(PYTHONPATH))
export PYTHONDONTWRITEBYTECODE := 1

ifeq ($(shell uname -s),Darwin)
BUILD_LOCK := lockf -k out/build.lock
else
BUILD_LOCK := flock out/build.lock
endif

.PHONY: check fetch windows-llvm-source host-llvm build verify package-name

check: check-scripts
	$(CLANG_FORMAT) --dry-run --Werror tests/jni-app/src/main/jni/greeting.cpp

fetch windows-llvm-source host-llvm build verify: | out

out:
	mkdir -p out

fetch:
	$(BUILD_LOCK) $(PYTHON) scripts/inputs.py

windows-llvm-source:
	$(BUILD_LOCK) bash scripts/prepare-windows-llvm.sh

build:
	$(BUILD_LOCK) bash scripts/build.sh build "$(HOST_LLVM)"

host-llvm:
	$(BUILD_LOCK) bash scripts/build.sh host-llvm "$(HOST_LLVM)"

verify:
	$(BUILD_LOCK) $(PYTHON) scripts/verify.py

package-name:
	@$(PYTHON) scripts/package.py --name

check-scripts: export MYPYPATH := $(BUILD_COMMON_PYTHON)$(if $(MYPYPATH),:$(MYPYPATH))
include build-common/mk/check.mk

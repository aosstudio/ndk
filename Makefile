PYTHON ?= python3
JOBS ?= 10
CLANG_FORMAT ?= clang-format-21
export PYTHON JOBS
BUILD_COMMON_PYTHON := $(abspath build-common/python)
export PYTHONPATH := $(BUILD_COMMON_PYTHON)$(if $(PYTHONPATH),:$(PYTHONPATH))
export PYTHONDONTWRITEBYTECODE := 1

.PHONY: check fetch host-llvm build verify package-name

check: check-scripts
	$(CLANG_FORMAT) --dry-run --Werror tests/jni-app/src/main/jni/greeting.cpp

fetch host-llvm build verify: | out

out:
	mkdir -p out

fetch:
	flock out/build.lock $(PYTHON) scripts/inputs.py

build:
	flock out/build.lock bash scripts/build.sh build "$(HOST_LLVM)"

host-llvm:
	flock out/build.lock bash scripts/build.sh host-llvm "$(or $(HOST_LLVM),out/host-llvm-x86_64-linux-gnu.tar.zst)"

verify:
	flock out/build.lock $(PYTHON) scripts/verify.py

package-name:
	@$(PYTHON) scripts/package.py --name

check-scripts: export MYPYPATH := $(BUILD_COMMON_PYTHON)$(if $(MYPYPATH),:$(MYPYPATH))
include build-common/mk/check.mk

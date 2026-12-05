# MegaBit Trajectories
#
# One entry point per job. Every target is offline, uses the standard library
# only, and fails loudly.
#
#   make check     prove the corpus is consistent (no writes)
#   make audit     check plus the value and coverage audit
#   make release   rebuild metrics, docs, splits, archive from the tree
#   make rollback  restore every repaired metadata file from the frozen tag

PYTHON ?= python3
TAG ?= dataset-v3.1-frozen

.PHONY: help check audit release docs splits metrics rollback clean

help:
	@sed -n 's/^#   //p' Makefile | head -12

check:
	$(PYTHON) scripts/validate.py --selftest
	$(PYTHON) retag_tools.py --selftest
	$(PYTHON) verify.py --quiet
	$(PYTHON) check_shape.py --quiet
	$(PYTHON) scripts/sanitize_paths.py --check
	$(PYTHON) scripts/rehash.py --check
	$(PYTHON) scripts/reconcile_index.py --check
	$(PYTHON) scripts/build_model_index.py --check
	$(PYTHON) scripts/build_splits.py --check
	$(PYTHON) scripts/metrics.py --check
	$(PYTHON) scripts/render_docs.py --check
	$(PYTHON) scripts/derive_file_match.py --check
	$(PYTHON) scripts/check_evidence.py --quiet
	$(PYTHON) scripts/validate.py --full
	$(PYTHON) scripts/verify_release.py
	@echo "check: every gate passed"

audit: check
	$(PYTHON) scripts/audit_value.py
	@echo "audit: coverage promises kept"

metrics:
	$(PYTHON) scripts/metrics.py

docs: metrics
	$(PYTHON) scripts/render_docs.py

splits:
	$(PYTHON) scripts/build_splits.py

release: splits metrics docs
	$(PYTHON) scripts/build_model_index.py --apply
	$(PYTHON) scripts/check_evidence.py --quiet
	$(PYTHON) scripts/validate.py --full --quiet
	$(PYTHON) scripts/release.py
	$(PYTHON) scripts/release.py --check
	$(PYTHON) scripts/verify_release.py
	@echo "release: two builds agree, archive verified"

rollback:
	bash scripts/rollback.sh $(TAG)

clean:
	rm -rf reports dist scripts/__pycache__ __pycache__
	@echo "clean: generated reports and archives removed"

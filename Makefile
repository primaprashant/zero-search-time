PYTHON ?= python

.PHONY: ingest onyx-zip onyx-smoke

ingest:
	$(PYTHON) scripts/build_index.py      # validate + regenerate corpus/index.json
	$(PYTHON) scripts/sync_onyx.py        # skipped automatically when SEARCH_BACKEND != onyx

onyx-zip:
	$(PYTHON) scripts/build_index.py
	$(PYTHON) scripts/build_onyx_zip.py

onyx-smoke:
	$(PYTHON) scripts/onyx_smoke.py

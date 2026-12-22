PY := $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)
export PYTHONPATH := src

.PHONY: install extract samples demo test calibrate check-secrets

install:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements-dev.txt

# usage: make extract FILE=samples/co_01.pdf   (FILE=- reads pasted text from stdin)
extract:
	@test -n "$(FILE)" || { echo "usage: make extract FILE=<path>" >&2; exit 2; }
	@$(PY) -m co_extract "$(FILE)"

# run the 6 provided samples (put them in samples/) and write outputs/<name>.json
samples:
	@mkdir -p outputs
	@for f in samples/*; do [ -f "$$f" ] || continue; b=$$(basename "$$f"); \
	  echo "== $$f" >&2; $(PY) -m co_extract "$$f" > "outputs/$${b%.*}.json" || exit 1; done

# offline demo on synthetic docs, no API key needed (regex baseline)
demo:
	@mkdir -p outputs_demo
	@for f in samples_demo/*; do b=$$(basename "$$f"); \
	  $(PY) -m co_extract --no-llm --explain "$$f" > "outputs_demo/$${b%.*}.json" 2>/dev/null || exit 1; done
	@ls outputs_demo

test:
	$(PY) -m pytest -q

# reliability table: make calibrate OUT=outputs LABELS=labels
calibrate:
	$(PY) scripts/calibrate.py $(or $(OUT),outputs) $(or $(LABELS),labels)

check-secrets:
	@! git ls-files | grep -E '(^|/)\.env$$' || { echo ".env is tracked" >&2; exit 1; }
	@! git grep -nIE 'sk-[A-Za-z0-9_-]{20,}' || { echo "possible API key in working tree" >&2; exit 1; }
	@! git log -p --all 2>/dev/null | grep -E 'sk-[A-Za-z0-9_-]{20,}' || { echo "possible API key in git history" >&2; exit 1; }
	@echo "no secrets found"

# Test and lint entry points for humans, editors (Neovim's :make), and coding agents. POSIX make, so
# BSD make runs it too.

.POSIX:
.PHONY: all tests lint

all: lint tests

tests:
	python3 -m unittest discover -s tests

# Some systems lack ruff or ty, so a missing tool skips its checks with a warning, not a failure.
lint:
	@if command -v ruff >/dev/null 2>&1; then \
		ruff format --check --quiet --output-format=concise && \
		ruff check --quiet --output-format=concise; \
	else \
		echo "lint: ruff not found; skipped formatting and lint checks" >&2; \
	fi
	@if command -v ty >/dev/null 2>&1; then \
		ty check --output-format=concise; \
	else \
		echo "lint: ty not found; skipped type checks" >&2; \
	fi

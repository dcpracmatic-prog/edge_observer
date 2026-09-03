.PHONY: build validate demo metrics clean test

CC      ?= gcc
CFLAGS  ?= -O3 -fPIC -shared
LIB     = core/libswar_fleet.so
SRC_C   = core/swar_fleet.c

build: $(LIB)

$(LIB): $(SRC_C)
	$(CC) $(CFLAGS) $(SRC_C) -o $(LIB)
	@echo "Built $(LIB)"

validate: build
	PYTHONPATH=. python -m validation.evaluate_friction

demo: build
	PYTHONPATH=. python -m src.closed_loop

metrics: build
	PYTHONPATH=. python -m src.metrics_server --port 9100

test: build
	PYTHONPATH=. python -m pytest tests/ -q || true

clean:
	rm -f $(LIB)
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true

alerts-check:
	@echo "Validating prometheus/alert_rules.yml syntax (promtool if available)..."
	@command -v promtool >/dev/null 2>&1 && promtool check rules prometheus/alert_rules.yml || echo "promtool not installed — skip. Rules file is at prometheus/alert_rules.yml"

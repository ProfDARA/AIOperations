.PHONY: up down logs test demo benchmark benchmark-v04 priority-examples lint-config
up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=80

test:
	python -m pytest -q

benchmark:
	python -m scripts.benchmark --output docs/benchmark-results.json

lint-config:
	python -c "import yaml; yaml.safe_load(open('compose.yaml')); yaml.safe_load(open('observability/loki.yml')); yaml.safe_load(open('observability/prometheus.yml'))"

demo:
	curl -fsS -X POST http://127.0.0.1:8000/api/demo/external_secret

benchmark-v04:
	python -m scripts.benchmark_v04 --seed 4242 --repeats 12 --output docs/benchmark-v04.json

priority-examples:
	python -m scripts.priority_examples --output docs/priority-v05-examples.json

# V0.6 synthetic episode-grouping benchmark, deterministic and frozen.
benchmark-v06:
	python -m scripts.benchmark_v06 --seed 606 --repeats 12 --output docs/benchmark-v06.json

# Local-only Python/JavaScript checks (does not start production integrations).
check-v06:
	python -m pytest -q
	python -m scripts.benchmark_v06 --seed 606 --repeats 12 --output /tmp/restuaji-v06-benchmark.json

# V0.7 invariant battery, no external services or model downloads.
benchmark-v07:
	python -m scripts.benchmark_v07 --output docs/benchmark-v07.json

check-v07:
	python -m pytest -q
	python -m scripts.benchmark_v07 --output /tmp/restuaji-v07-benchmark.json
	node --check app/static/v07.js
	node --check app/static/v06.js
	node --check app/static/app.js
	python -m compileall -q app scripts tests

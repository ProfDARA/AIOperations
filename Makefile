.PHONY: up down logs test demo benchmark benchmark-v04 lint-config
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

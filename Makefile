# LotLens tasks. Windows without make: use .\make.ps1 <target> (same targets).
PY ?= .venv/bin/python
ifeq ($(OS),Windows_NT)
PY = .venv/Scripts/python.exe
endif

.PHONY: setup data train app-db eval build dev api ui test docker zip

setup:            ## Python venv + packages, frontend packages
	python -m venv .venv
	$(PY) -m pip install -r ml/requirements.txt
	cd frontend && npm ci

data:             ## real listings -> Demo Motors inventory (data/build), then the seeded simulator
	$(PY) ml/build_dataset.py
	$(PY) ml/simulate.py

train:            ## survival model + 3 baselines on the 80/20 date split
	$(PY) ml/train.py

app-db:           ## compact data/lotlens_app.db (self-checked against the build data)
	$(PY) ml/export_app_db.py

eval:             ## docs/evaluation_results.json + docs/evaluation_report.md (+ README results block)
	$(PY) ml/evaluate.py

build:            ## production build of the React app (served by FastAPI)
	cd frontend && npm run build

dev: build        ## one URL: http://localhost:8000 (no API key needed)
	$(PY) -m uvicorn app.main:app --app-dir backend --port 8000 --reload --reload-dir backend

api:              ## API only on :8000 (pair with make ui for hot reload)
	$(PY) -m uvicorn app.main:app --app-dir backend --port 8000 --reload --reload-dir backend

ui:               ## Vite dev server on :5173, proxies /api to :8000
	cd frontend && npm run dev

test:             ## pytest (backend + ml) and Vitest
	$(PY) -m pytest -q backend/tests ml/tests
	cd frontend && npm test

docker:           ## build and run the deployable image on :8080
	docker build -t lotlens .
	docker run --rm -p 8080:8080 lotlens

zip:              ## submission ZIP (no secrets, node_modules, build DB); checks size and scans for keys
	$(PY) scripts/make_zip.py

# IntelliTraffic AI

AI-powered traffic violation detection and fine management. Final year research project for Sri Lankan roads.

A camera recording goes in. The system tracks each vehicle, finds possible violations, reads the number plate and stores evidence. A police officer reviews every case. Only an approved case becomes a fine, which the owner can see, pay or appeal.

> **Prototype.** Vehicle records and payments are simulated. The system is not connected to the Department of Motor Traffic or GovPay, and the fine amounts are placeholders.

## Status

| Violation | How it is detected | Needs |
| --- | --- | --- |
| Over-speeding | Tracking and a calibrated road plane | Camera calibration |
| Red light | Signal colour and stop-line crossing | Stop line and signal area |
| Wrong way | Direction of travel | Permitted direction |
| Illegal parking | Time inside a no-parking zone | Zone |
| Lane violation | Crossing a solid line | Lane line |
| No helmet, no seat belt, phone use | Second model on the vehicle picture | **A trained model, not included** |

The rules are tested on a computer-drawn video with known answers. That shows the software works; it says nothing about accuracy on real roads. Measuring that is the research part, see [docs/EVALUATION.md](docs/EVALUATION.md).

## Structure

```text
ai_engine/   trafficai package: tracking, rules, plate reading, evaluation, training
backend/     FastAPI application, detection worker, database migrations
frontend/    React application for officers, administrators and vehicle owners
docs/        Architecture, security, models, camera setup, evaluation
```

## Run it for development

Needs Python 3.11 or newer and Node.js 22 or newer. SQLite is used when no database is configured.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e "./ai_engine[vision]" -e "./backend[dev]"

cd backend
python -m app.cli init-env
python -m app.cli init-db --demo
python -m trafficai demo-video var/demo.mp4
```

Then start three terminals:

```powershell
cd backend; python -m uvicorn app.main:app --port 8000
cd backend; python -m app.worker
cd frontend; npm install; npm run dev
```

Open http://localhost:5173. The demo accounts and their password are in `backend/var/demo-accounts.txt`. Sign in as `officer1@demo.example`, upload `backend/var/demo.mp4` and review what the worker finds.

For real video, get a YOLO model first: [docs/MODELS.md](docs/MODELS.md).

## Run it with Docker and MySQL

```bash
cd backend && python -m app.cli init-env && cd ..
docker compose --env-file backend/.env up --build
docker compose --env-file backend/.env exec api python -m app.cli create-admin you@example.com "Your Name"
```

Open http://localhost:8080.

## Tests

```bash
cd ai_engine && pytest
cd backend && pytest
cd frontend && npm test
```

GitHub Actions runs all of them, the backend on both SQLite and MySQL. API documentation is at `/api/docs` during development and in [docs/openapi.json](docs/openapi.json).

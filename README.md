# VR AI Construction

Describe a house out loud and walk through it on a Meta Quest a couple of minutes later.
Your voice is transcribed by Whisper, turned into a floor plan by an LLM, built into walls,
doors, windows, stairs, paint, furniture and a landscaped yard, and placed around you in VR. A
web dashboard runs the same project as a construction job: floor-plan editing, schedule,
budget, permits, punch list, CRM and an AI copilot.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/Python-3.12-green.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688.svg)
![Vue 3](https://img.shields.io/badge/Vue-3-42b883.svg)
![Meta Spatial SDK](https://img.shields.io/badge/Meta%20Spatial%20SDK-Quest%202%2F3-7b68ee.svg)

```
construction-quest (Kotlin, Quest)  ──HTTP/WS──►  backend-core/backend (FastAPI)  ◄──HTTP──  backend-core/dashboard (Vue 3)
                                                          │
                                       PostgreSQL · pm-mcp · Claude/Groq/Ollama/Gemini · Stable Diffusion · Whisper
```

The three parts share no code. They agree only on the JSON sent between them.

## Features

**In the headset**
- **Two spoken prompts.** First describe the floor plan, then, standing inside the house, its look.
  Each prompt is shown on a panel to confirm or record again.
- **A real house at real size.** Rooms come from a rectangle (or split-tree) layout. Doorways,
  windows, bay windows, patio doors, stairs and upper floors are cut and built by the backend.
- **Talk to change it.** In a saved house, hold the right grip and say what to change ("make the
  kitchen bigger", "paint the bedroom sage", "a sectional in the family room"). The backend saves
  it as a new floor-plan version and the house is rebuilt around you.
- **Grab furniture and put it where you want it.** Aim at a piece, hold, and drag it along the
  floor. Let go and it stays exactly there; the move is saved. A quick tap turns it 90°.
- **Rendered look.** Stable Diffusion draws the outside of the house from your second prompt.
  You can accept the picture, re-record the prompt, or start over.
- **Controllers or hands.** Every action also works with hand tracking.

**On the dashboard** (`http://<server>:8081`)
- **Design studio.** The floor plan drawn by floor, with an editor for rooms, sizes, doorways,
  paint and the entry, typed changes through the same planner, and version history with restore.
- **Furniture per room.** Each room's pieces and style, editable under the plan.
- **Room styles.** Pick a room type from the dropdown (kitchen, living, family, dining, bedroom,
  office, bathroom) and define a reusable look: colours, cabinetry, paint, and the pieces it
  brings (each optionally a photo model). Every room type uses the same structure.
- **Model libraries.** Turn a photo, or a description Stable Diffusion draws, into a 3D model of a
  plant or a piece of furniture. You can turn it to face the right way and recolour it.
  The side the photo can't see is guessed, so cabinet-like pieces (islands, counters, cabinets,
  dressers, appliances, fireplaces) get a solid back wherever the guess left it open.
- **Construction controls.** A schedule (Gantt, templates, baseline), budget with earned value,
  expenses and change orders, permits and inspections with gate tasks, the punch list, and
  crew & equipment. The construction plan lives in [pm-mcp](#pm-mcp), a board shared with other
  agents and apps.
- **CRM and AI copilot.** A pipeline board, client activity, AI insights and email drafts
  (never sent automatically), and a copilot that answers from the project's real data.
- **Load to VR.** Opened inside the headset, the dashboard sends a project's house to the
  headset.

## Controls

| Action | Controllers | Hands |
|---|---|---|
| Speak (hold) / confirm | **A** | Right pinch |
| Retry / edit prompt | **B** | Right thumb tap |
| Speak a change to the house (hold, saved house) | Right grip | Left pinch, held |
| Grab and move furniture (hold on a piece, release to place) | Right trigger or grip | Right pinch |
| Turn a piece 90° | Quick tap on it | Quick pinch on it |
| Teleport | Right trigger | Left pinch |
| Walk / turn | Left stick / right stick | Left thumb swipes, or drag a left pinch sideways |
| Back to the panels | Left trigger | Left thumb swipe back, or pull a left pinch toward you |
| X-ray (hide walls and roof) / room labels | **X** / **Y** | Left thumb tap (x-ray) |
| Clear the house | **B** while walking | — |

## Getting started

### Requirements

- Meta Quest 2 or 3 with developer mode, and `adb`
- Python 3.12, Node.js 18+, Docker (for PostgreSQL)
- Android Studio, or Gradle 9.3 with the Android SDK and JDK 17
- An NVIDIA GPU is recommended for Stable Diffusion (it falls back to CPU)
- At least one planner: an Anthropic, Groq or Gemini key, or Ollama running locally
- [pm-mcp](#pm-mcp) at `/development/pm-mcp` for the construction plan (optional; the rest works without it)

### Backend and dashboard

```bash
cd backend-core/backend
cp .env.example .env                  # planner keys, database, 3D-model provider
python3.12 -m venv venv && venv/bin/pip install -r requirements.txt
docker compose up -d postgres pgadmin # the database; the backend runs natively

cd ../..
./start_all.sh                        # pm-mcp :8765, backend :8000, dashboard built for Apache :8081
```

The backend applies database migrations when it starts. `start_all.sh` builds the dashboard into `dist/`, which Apache
serves on :8081 and proxies to the backend (`deploy/apache/vr-construction.conf`).
`DASHBOARD_DEV=1 ./start_all.sh` runs the Vite dev server on :3001 instead. `./stop_all.sh` stops
everything, and `./restart_backend.sh` restarts only the API. Interactive API docs are at
`http://<server>:8000/docs`.

To add an example house, run `python -m scripts.seed_example_floor_plan` in `backend-core/backend`.
`python -m scripts.refinish_models` brings models made before solid backs up to date.
It creates "Maple Hollow Cottage".

### Headset app

The headset reaches the backend by LAN IP. Set it once in `construction-quest/gradle.properties`
(`serverHost=192.168.x.y`, or pass `-PserverHost=…`). The dashboard's `.env` and `.env.production`
hold the same address.

```bash
cd construction-quest
gradle wrapper --gradle-version 9.3.1   # the wrapper script is not committed
./gradlew installDebug                  # Quest connected over adb
```

Or open `construction-quest/` in Android Studio and run it. `local.properties` (the SDK path) must
exist.

## Configuration

| Where | What |
|---|---|
| `backend-core/backend/.env` | Database URL; planner keys and models (`ANTHROPIC_API_KEY`, `GROQ_API_KEY`, `OLLAMA_URL`, `GEMINI_API_KEY`); `PLANT_MODEL_PROVIDER` with `REPLICATE_API_TOKEN` or `TRIPOSR_DIR`; `PM_MCP_URL`. `app/config.py` lists every setting. |
| `backend-core/dashboard/.env`, `.env.production` | API, WebSocket and file URLs for the dev server and the Apache build |
| `construction-quest/gradle.properties` | `serverHost`, from which `SERVER_URL`, `WS_URL` and `DASHBOARD_URL` are generated |

**Planner chain.** A new house tries Claude, then Groq, Ollama and Gemini; a change to an
existing one tries Groq first. A missing key or server skips that planner. A failure, a timeout
or an unparsable answer moves on to the next. The backend log line `🧠 Plan generated by <name>`
says which planner answered.

### pm-mcp

Phases, tasks, permits, inspections, budget lines, expenses and change orders are kept in pm-mcp,
an MCP project board shared with AI agents and other apps. The backend reaches it over HTTP
(`services/pm_client.py`). If it is down, the project-control pages report it, and houses,
floor plans and the CRM keep working.

## Testing

```bash
cd backend-core/backend && source venv/bin/activate && pytest          # in-memory SQLite; pm-mcp tests start their own server
cd backend-core/dashboard && npx vitest run && npm run lint && npm run build   # build runs vue-tsc first
cd construction-quest && ./gradlew test assembleDebug
```

## Repository layout

```
backend-core/
  backend/        FastAPI app: api/v1 (routes), services (planning, geometry, furniture,
                  exterior, paint, styles, models, project controls, CRM, AI), models, alembic, tests
  dashboard/      Vue 3 + Quasar + Pinia app
construction-quest/
  app/            Kotlin app on the Meta Spatial SDK: ImmersiveActivity (voice flow, input,
                  panels), HouseGenerator (geometry → entities), FurnitureBuilder (grab and move),
                  ExteriorBuilder, MeshInstances, ProgressBar
deploy/apache/    Apache site for the dashboard on :8081
start_all.sh, stop_all.sh, restart_backend.sh
```

[CLAUDE.md](CLAUDE.md) is the detailed technical reference. It covers the geometry contract
between the backend and the headset, the layout formats, furniture placement, the voice state
machine and known gotchas.

## License

MIT. See [LICENSE](LICENSE).

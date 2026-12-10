# Backend (FastAPI)

The API behind the headset and the dashboard. It handles speech-to-text, floor-plan planning
through an LLM chain, house geometry, furniture, exteriors and paint, Stable Diffusion
renderings, 3D models from photos, project controls (through pm-mcp), the CRM and the AI
copilot. See the [root README](../../README.md) for the whole system and
[CLAUDE.md](../../CLAUDE.md) for the technical reference.

## Run

```bash
cp .env.example .env                       # see the comments in it; app/config.py has every setting
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
docker compose up -d postgres pgadmin      # PostgreSQL on :5433, pgAdmin on :8080
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Bind `0.0.0.0` so the headset can reach the server. Migrations run on startup.
`../../start_all.sh` also starts pm-mcp and the dashboard.

```bash
alembic revision --autogenerate -m "message"   # after changing a model
python -m scripts.seed_example_floor_plan      # add the example house "Maple Hollow Cottage"
python -m scripts.refinish_models              # give older photo models double-sided materials and solid backs
pytest                                         # all tests (in-memory SQLite)
pytest tests/test_vr_furniture.py -k move      # a subset
```

## Layout

| Path | Contents |
|---|---|
| `app/main.py` | App setup: routers under `/api/v1`, CORS, gzip, rate limiting, request ids, static file mounts |
| `app/api/v1/` | Routes, kept thin: `planning`, `projects` (floor plans, furniture, geometry), `project_controls`, `voice`, `image`, `plants` / `furniture` (model libraries), `room_styles`, `crm`, `assistant`, `resources`, `materials`, `designs`, `ws` |
| `app/services/` | The logic. Planning: `ai_planning_service`, `layout_check`. Geometry: `vr_geometry_service`, `vr_stairs`, `vr_floors`, `vr_paint`, `vr_exterior`, `vr_plants`, `vr_furniture`. Plans and styles: `floor_plan_service`, `room_style_service`. Models: `plant_model_service`, `model_colors`. Images: `ai_image_service`. Construction: `project_controls_service`, `pm_client`. CRM and AI: `crm_service`, `ai_assistant_service` |
| `app/models/`, `app/schemas/` | SQLAlchemy models, Pydantic schemas |
| `alembic/` | Migrations, the only thing that creates tables |
| `tests/` | pytest suite; plan-backed routes start a real pm-mcp server once per run |
| `scripts/` | One-off commands (example house) |

The geometry the headset builds is in metres and the AI's sizes are in feet. The constants
shared with the Kotlin side (`WALL_T`, `FT_TO_M`, the yaw convention) must stay in step with
`HouseGenerator.kt` (see CLAUDE.md).

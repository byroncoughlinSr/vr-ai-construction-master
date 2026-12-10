"""Bring the 3D models made from photos up to date: materials drawn from both sides,
and a solid back on cabinet-like furniture (``model_backs``). Each changed model gets a
new file name, so the headset loads it again.

Run from backend-core/backend with the venv active:
    python -m scripts.refinish_models
"""

from app.database import SessionLocal
from app.models.plant_model import PlantModel
from app.services import plant_model_service


def main() -> None:
    """Refinish every ready model and print what changed."""
    with SessionLocal() as db:
        ready = db.query(PlantModel).filter(PlantModel.status == "ready").order_by(PlantModel.id).all()
        for model in ready:
            try:
                covered = plant_model_service.refinish(db, model)
            except plant_model_service.PlantModelError as e:
                print(f"{model.id:>4} {model.name}: skipped ({e})")
                continue
            if covered is None:
                print(f"{model.id:>4} {model.name}: already up to date")
            elif covered:
                print(f"{model.id:>4} {model.name}: closed {covered:.0%} of its back")
            else:
                print(f"{model.id:>4} {model.name}: drawn from both sides")


if __name__ == "__main__":
    main()

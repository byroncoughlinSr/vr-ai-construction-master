"""3D models of real plants and furniture, made from a photo (or a description).

The procedural plants in ``vr_plants`` look like *a* rose; this makes *that* rose:
someone uploads a photo of the plant they bought (or describes it, and Stable
Diffusion draws it), an image-to-3D model turns it into a textured ``.glb``, and
every plan that names the plant ("coral rose") draws the model instead. Furniture
works the same way (``kind`` "furniture"): a photo of grandma's armchair becomes
the model every piece named "Grandma's armchair" is drawn with (``vr_furniture``).

Providers (``settings.plant_model_provider``):

- ``replicate``: a hosted image-to-3D model (``settings.replicate_3d_model``,
  TRELLIS by default). Needs ``REPLICATE_API_TOKEN``; the photo leaves the machine.
- ``triposr``: TripoSR (MIT) run as a subprocess from a local clone
  (``settings.triposr_dir``). No GPU is needed, but on a CPU it takes minutes and
  several GB of RAM, so it runs one model at a time.

Whatever comes back is normalised (``normalize_glb``) to stand 1 m tall with its
base centred on the origin, so the headset scales it by the plant's height.
Files: ``<plant_models_dir>/<id>/source.jpg`` and ``model-<n>.glb``, served under
``/plant_models``.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import math
import shutil
import sys
import tempfile
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from .. import ai_usage
from ..background import run_in_background
from ..config import settings
from ..database import SessionLocal
from ..models.plant_model import PlantModel
from . import model_backs, model_colors
from .vr_exterior import color_hex

logger = logging.getLogger(__name__)

KINDS = ("plant", "furniture")
ORIGINAL_COLORS = "original.glb"  # in a model's folder once it has been recoloured
MAX_PHOTO_BYTES = 15 * 1024 * 1024
PHOTO_MAX_SIDE = 1024
URL_PREFIX = "/plant_models"

# One model at a time: TripoSR on a CPU needs most of the machine's memory, and
# Replicate bills per run.
_lock = asyncio.Lock()
_active: set[int] = set()


class PlantModelError(Exception):
    """A model could not be made; the message says why, for the dashboard."""


# --- Files ----------------------------------------------------------------------

def models_root() -> Path:
    """The folder every model's files live under (PLANT_MODELS_DIR)."""
    return Path(settings.plant_models_dir)


def model_folder(model_id: int) -> Path:
    """Model ``model_id``'s own folder."""
    return models_root() / str(model_id)


def file_url(relative: str | None) -> str | None:
    """The URL a file ``relative`` to the models folder is served at, or None."""
    return f"{URL_PREFIX}/{relative}" if relative else None


def prepare_photo(data: bytes) -> bytes:
    """The photo as a JPEG at most ``PHOTO_MAX_SIDE`` px on a side (transparent
    parts on white). Raises PlantModelError when it is not an image."""
    from PIL import Image, ImageOps

    if not data:
        raise PlantModelError("the photo is empty")
    if len(data) > MAX_PHOTO_BYTES:
        raise PlantModelError(f"the photo is over {MAX_PHOTO_BYTES // (1024 * 1024)} MB")
    try:
        image = Image.open(io.BytesIO(data))
        image = ImageOps.exif_transpose(image)
    except Exception as e:
        raise PlantModelError(f"that is not an image the server can read ({e})")
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.split()[-1])
        image = background
    else:
        image = image.convert("RGB")
    image.thumbnail((PHOTO_MAX_SIDE, PHOTO_MAX_SIDE))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=90)
    return out.getvalue()


def normalize_glb(raw: Path, out: Path, up_axis: str = "y", solid_back: bool = False) -> dict:
    """Stand the model up (y up), centre its base on the origin, make it 1 m tall, draw
    its materials from both sides, give it a solid back (``solid_back``: a cabinet-like
    piece whose photo faces +z, ``model_backs.close_back``), and write it as ``out``.
    Returns ``{"aspect": width / height, "triangles": n}``."""
    import numpy as np
    import trimesh

    try:
        scene = trimesh.load(str(raw), force="scene")
    except Exception as e:
        raise PlantModelError(f"the 3D model could not be read ({e})")
    if not scene.geometry:
        raise PlantModelError("the 3D model is empty")
    if up_axis == "z":
        scene.apply_transform(trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
    lo, hi = scene.bounds
    size = hi - lo
    if size[1] <= 1e-6:
        raise PlantModelError("the 3D model is flat")
    move = trimesh.transformations.translation_matrix([-(lo[0] + hi[0]) / 2, -lo[1], -(lo[2] + hi[2]) / 2])
    scale = np.eye(4)
    scale[:3, :3] *= 1.0 / size[1]
    scene.apply_transform(scale @ move)
    model_backs.double_sided(scene)
    if solid_back:
        covered = model_backs.close_back(scene)
        if covered:
            logger.info(f"🪵 Closed {covered:.0%} of the back of {out.parent.name}/{out.name}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(scene.export(file_type="glb"))
    triangles = sum(len(g.faces) for g in scene.geometry.values() if hasattr(g, "faces"))
    return {"aspect": round(float(max(size[0], size[2]) / size[1]), 3), "triangles": int(triangles)}


# --- Providers --------------------------------------------------------------------

class Provider:
    name = "none"
    up_axis = "y"  # which way is up in what it returns

    @property
    def faces_photo(self) -> bool:
        """Whether its models face the photo toward +z, so -z is the side nobody saw."""
        return False

    def problem(self) -> str | None:
        """Why it cannot run, or None when it is ready."""
        return "3D plant models are turned off (PLANT_MODEL_PROVIDER=none)"

    async def reconstruct(self, image: Path, workdir: Path) -> Path:
        """Turn ``image`` into a 3D model file in ``workdir``; returns its path."""
        raise PlantModelError(self.problem() or "not available")


class ReplicateProvider(Provider):
    """A hosted image-to-3D model on Replicate (https://replicate.com)."""

    name = "replicate"
    API = "https://api.replicate.com/v1"
    POLL_SECONDS = 3.0

    def problem(self) -> str | None:
        """Why Replicate can't make models (no API token), or None."""
        if not settings.replicate_api_token:
            return "set REPLICATE_API_TOKEN in the backend's .env to make 3D models on Replicate"
        return None

    @property
    def faces_photo(self) -> bool:
        """TRELLIS turns the photographed side toward +z; other models are unknown."""
        return "trellis" in settings.replicate_3d_model.lower()

    def _headers(self) -> dict:
        """The authorization header for Replicate's API."""
        return {"Authorization": f"Bearer {settings.replicate_api_token}"}

    def _input(self, image_url: str) -> dict:
        """The prediction input for the configured model (TRELLIS or another image-to-3D model) from ``image_url``."""
        model = settings.replicate_3d_model.lower()
        if "trellis" in model:
            data: dict[str, Any] = {
                "images": [image_url], "generate_model": True, "texture_size": 1024, "mesh_simplify": 0.95,
            }
        else:
            data = {"image": image_url}
        if settings.replicate_3d_input:
            try:
                data.update(json.loads(settings.replicate_3d_input))
            except ValueError:
                logger.warning("⚠️  REPLICATE_3D_INPUT is not a JSON object; ignored")
        return data

    async def _version(self, client) -> str:
        """The version id of the configured model (looked up when the setting doesn't pin one)."""
        model = settings.replicate_3d_model
        if ":" in model:
            return model.split(":", 1)[1]
        r = await client.get(f"{self.API}/models/{model}", headers=self._headers())
        if r.status_code in (401, 403):
            raise PlantModelError(f"Replicate rejected REPLICATE_API_TOKEN ({r.status_code}); check it in the backend's .env")
        if r.status_code != 200:
            raise PlantModelError(f"Replicate has no model '{model}' ({r.status_code})")
        version = (r.json().get("latest_version") or {}).get("id")
        if not version:
            raise PlantModelError(f"Replicate model '{model}' has no published version")
        return version

    async def _upload(self, client, image: Path) -> str:
        """Upload ``image`` to Replicate. Returns its URL there."""
        r = await client.post(
            f"{self.API}/files", headers=self._headers(),
            files={"content": (image.name, image.read_bytes(), "image/jpeg")},
        )
        if r.status_code in (200, 201):
            url = (r.json().get("urls") or {}).get("get")
            if url:
                return url
        logger.warning(f"⚠️  Replicate file upload failed ({r.status_code}); sending the photo inline")
        return "data:image/jpeg;base64," + base64.b64encode(image.read_bytes()).decode()

    async def reconstruct(self, image: Path, workdir: Path) -> Path:
        """Make a .glb from ``image`` on Replicate and download it into ``workdir``. Returns its path; raises PlantModelError."""
        import httpx

        if self.problem():
            raise PlantModelError(self.problem())
        deadline = time.monotonic() + settings.plant_model_timeout_seconds
        async with httpx.AsyncClient(timeout=60.0) as client:
            version = await self._version(client)
            image_url = await self._upload(client, image)
            r = await client.post(
                f"{self.API}/predictions", headers=self._headers(),
                json={"version": version, "input": self._input(image_url)},
            )
            if r.status_code not in (200, 201):
                raise PlantModelError(f"Replicate refused the job ({r.status_code}): {r.text[:300]}")
            prediction = r.json()
            logger.info(f"🌱 Replicate prediction {prediction.get('id')} started ({settings.replicate_3d_model})")
            while prediction.get("status") not in ("succeeded", "failed", "canceled"):
                if time.monotonic() > deadline:
                    raise PlantModelError("Replicate took too long")
                await asyncio.sleep(self.POLL_SECONDS)
                r = await client.get(prediction["urls"]["get"], headers=self._headers())
                if r.status_code == 200:
                    prediction = r.json()
            # Replicate bills by GPU run time; failed runs that used the GPU are billed too.
            ai_usage.record("replicate", settings.replicate_3d_model, feature="3d-model",
                            seconds=float((prediction.get("metrics") or {}).get("predict_time") or 0),
                            ok=prediction["status"] == "succeeded", meta={"prediction": prediction.get("id")})
            if prediction["status"] != "succeeded":
                raise PlantModelError(f"Replicate {prediction['status']}: {prediction.get('error') or 'no reason given'}")
            url = _find_model_url(prediction.get("output"))
            if not url:
                raise PlantModelError("Replicate returned no 3D model file")
            r = await client.get(url, follow_redirects=True, timeout=120.0)
            if r.status_code != 200:
                raise PlantModelError(f"could not download the model from Replicate ({r.status_code})")
        raw = workdir / ("raw" + Path(url.split("?")[0]).suffix.lower())
        raw.write_bytes(r.content)
        return raw


def _find_model_url(output: Any) -> str | None:
    """The first .glb (else .obj/.ply) link anywhere in a prediction's output."""
    found: list[str] = []

    def walk(value: Any):
        """Collect every http URL in ``value`` (nested dicts and lists)."""
        if isinstance(value, str) and value.startswith("http"):
            found.append(value)
        elif isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                walk(v)

    walk(output)
    for ext in (".glb", ".gltf", ".obj"):
        for url in found:
            if url.split("?")[0].lower().endswith(ext):
                return url
    return None


class TripoSRProvider(Provider):
    """TripoSR (https://github.com/VAST-AI-Research/TripoSR) run from a local clone."""

    name = "triposr"
    up_axis = "z"  # its meshes come out z-up (its demo app turns them for display)

    def _dir(self) -> Path | None:
        """The local TripoSR clone (TRIPOSR_DIR), or None."""
        return Path(settings.triposr_dir).expanduser() if settings.triposr_dir else None

    def problem(self) -> str | None:
        """Why TripoSR can't run (no clone, no run.py), or None."""
        folder = self._dir()
        if not folder:
            return "set TRIPOSR_DIR to a clone of github.com/VAST-AI-Research/TripoSR to make 3D models locally"
        if not (folder / "run.py").is_file():
            return f"TRIPOSR_DIR ({folder}) has no run.py"
        return None

    async def _run(self, image: Path, out: Path, bake: bool) -> tuple[int, str]:
        """Run TripoSR on ``image`` into ``out`` (``bake``: with a baked texture). Returns its exit code and output."""
        cmd = [
            settings.triposr_python or sys.executable, "run.py", str(image.resolve()),
            "--output-dir", str(out.resolve()), "--mc-resolution", str(settings.triposr_mc_resolution),
            "--model-save-format", "glb",
        ]
        if bake:
            cmd += ["--bake-texture", "--texture-resolution", "1024"]
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=str(self._dir()), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        try:
            output, _ = await asyncio.wait_for(proc.communicate(), timeout=settings.plant_model_timeout_seconds)
        except asyncio.TimeoutError:
            proc.kill()
            raise PlantModelError("TripoSR took too long")
        return proc.returncode, output.decode(errors="replace")[-800:]

    async def reconstruct(self, image: Path, workdir: Path) -> Path:
        """Make a .glb from ``image`` with TripoSR in ``workdir`` (falling back to vertex colours if baking fails). Returns its path."""
        if self.problem():
            raise PlantModelError(self.problem())
        out = workdir / "triposr"
        bake = settings.triposr_bake_texture
        code, log = await self._run(image, out, bake)
        if code != 0 and bake:
            # Texture baking needs an OpenGL context, which a headless server may not have.
            logger.warning(f"⚠️  TripoSR texture baking failed, retrying with vertex colors: {log[-200:]}")
            shutil.rmtree(out, ignore_errors=True)
            code, log = await self._run(image, out, False)
        if code != 0:
            raise PlantModelError(f"TripoSR failed: {log[-300:]}")
        return _triposr_result(out / "0")


def _triposr_result(folder: Path) -> Path:
    """TripoSR's mesh as one file: a baked texture is written beside an .obj."""
    glb = folder / "mesh.glb"
    if glb.is_file():
        return glb
    obj, texture = folder / "mesh.obj", folder / "texture.png"
    if not obj.is_file():
        raise PlantModelError("TripoSR wrote no mesh")
    if not texture.is_file():
        return obj
    import trimesh
    from PIL import Image

    mesh = trimesh.load(str(obj), force="mesh", process=False)
    uv = getattr(mesh.visual, "uv", None)
    if uv is not None:
        mesh.visual = trimesh.visual.TextureVisuals(uv=uv, image=Image.open(texture))
    combined = folder / "mesh-textured.glb"
    combined.write_bytes(trimesh.Scene(mesh).export(file_type="glb"))
    return combined


PROVIDERS = {"replicate": ReplicateProvider, "triposr": TripoSRProvider}


def get_provider() -> Provider:
    """The provider PLANT_MODEL_PROVIDER names (``none`` when unknown)."""
    return PROVIDERS.get((settings.plant_model_provider or "none").strip().lower(), Provider)()


def provider_status() -> dict:
    """``{provider, provider_ready, provider_problem}`` for the dashboard."""
    provider = get_provider()
    problem = provider.problem()
    return {"provider": provider.name, "provider_ready": problem is None, "provider_problem": problem}


# --- Pictures from descriptions -------------------------------------------------------

async def image_from_description(description: str, out: Path, kind: str = "plant") -> Path:
    """Draw the plant (or piece of furniture) with Stable Diffusion, whole and on
    plain white, for the 3D model."""
    from . import get_image_service

    if kind == "furniture":
        prompt = (
            f"{description}, a single piece of furniture, whole, three-quarter front view, "
            "isolated on a plain white background, product photo, studio lighting, sharp focus"
        )
        negative = "cropped, room, multiple objects, cut off, text, watermark, people, blurry, dark background"
    else:
        prompt = (
            f"{description}, a single whole plant, full plant visible from the ground up, side view, "
            "isolated on a plain white background, product photo, sharp focus, natural colors"
        )
        negative = "cropped, multiple plants, cut off, text, watermark, people, hands, blurry, dark background"
    result = await get_image_service().generate_image(
        prompt=prompt,
        negative_prompt=negative,
        width=512, height=512, num_inference_steps=30, guidance_scale=7.5,
        generation_id=f"plant-{uuid.uuid4().hex[:8]}",
    )
    if not result.get("success") or not result.get("images"):
        raise PlantModelError(f"could not draw the plant: {result.get('error', 'no image')}")
    out.write_bytes(prepare_photo(Path(result["images"][0]["path"]).read_bytes()))
    return out


# --- The library ------------------------------------------------------------------

def serialize(model: PlantModel) -> dict:
    """``model`` as the API returns it (URLs, status, turn, height, recolour state)."""
    return {
        "id": model.id,
        "kind": model.kind or "plant",
        "name": model.name,
        "description": model.description,
        "source": model.source,
        "provider": model.provider,
        "status": model.status,
        "error": model.error,
        "height_ft": model.height_ft,
        "aspect": model.aspect,
        "triangles": model.triangles,
        "turn": model.turn or 0,
        "recolored": (model_folder(model.id) / ORIGINAL_COLORS).exists(),
        "image_url": file_url(model.image_path),
        "model_url": file_url(model.model_path) if model.status == "ready" else None,
        "created_at": model.created_at.isoformat() if model.created_at else None,
    }


def list_models(db: Session, kind: str | None = None) -> list[PlantModel]:
    """Every model, or only those of ``kind`` (plant | furniture), by name."""
    query = db.query(PlantModel)
    if kind:
        query = query.filter(PlantModel.kind == kind)
    models = query.order_by(PlantModel.name, PlantModel.id).all()
    # A job this process is not running was cut off by a restart.
    stale = [m for m in models if m.status in ("pending", "generating") and m.id not in _active]
    for m in stale:
        m.status, m.error = "failed", "interrupted by a server restart; try again"
    if stale:
        db.commit()
    return models


@lru_cache(maxsize=64)
def _footprint(path: str) -> tuple[float, float] | None:
    """A model's size along x and z per metre of height (files are 1 m tall and never
    rewritten in place, so the name is a safe cache key)."""
    import trimesh

    try:
        size = trimesh.load(path, force="scene").extents
    except Exception:
        return None
    return round(float(size[0] / size[1]), 3), round(float(size[2] / size[1]), 3)


def ready_models(db: Session, kind: str = "plant") -> list[dict]:
    """The finished models of one kind, as ``vr_exterior.build_exterior`` (plants) and
    ``vr_furniture.build_furniture`` (furniture) take them. Furniture also carries its
    ``footprint``, so it is placed at its real size."""
    models = []
    for m in (db.query(PlantModel).filter(PlantModel.status == "ready", PlantModel.kind == kind)
              .order_by(PlantModel.id.desc()).all()):
        if not m.model_path:
            continue
        model = {"id": m.id, "name": m.name, "url": file_url(m.model_path), "aspect": m.aspect,
                 "height_ft": m.height_ft, "turn": m.turn or 0}
        path = models_root() / m.model_path
        if kind == "furniture" and path.exists():
            model["footprint"] = _footprint(str(path))
        models.append(model)
    return models


def create(
    db: Session, name: str, photo: bytes | None = None, description: str | None = None,
    height_ft: float | None = None, kind: str = "plant",
) -> PlantModel:
    """Add a plant (or piece of furniture) to the library (committed); ``start`` then
    makes its model."""
    if kind not in KINDS:
        raise PlantModelError(f"unknown kind '{kind}'")
    thing = "plant" if kind == "plant" else "piece"
    name = " ".join(str(name or "").split())[:120]
    description = " ".join(str(description or "").split())[:500] or None
    if not name:
        raise PlantModelError(
            "give the plant a name, e.g. 'Coral rose'" if kind == "plant"
            else "give the piece a name, e.g. 'Grandma's armchair'"
        )
    if not photo and not description:
        raise PlantModelError(f"add a photo of the {thing} or describe it")
    jpeg = prepare_photo(photo) if photo else None
    if height_ft is not None and not (0.1 <= height_ft <= 150):
        raise PlantModelError("the height should be between 0.1 and 150 ft")
    model = PlantModel(
        kind=kind, name=name, description=description, source="photo" if jpeg else "description",
        status="pending", height_ft=height_ft,
    )
    db.add(model)
    db.flush()
    if jpeg:
        folder = model_folder(model.id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "source.jpg").write_bytes(jpeg)
        model.image_path = f"{model.id}/source.jpg"
    db.commit()
    db.refresh(model)
    logger.info(f"🌱 {kind.title()} model {model.id} '{model.name}' added (from {model.source})")
    return model


def delete(db: Session, model: PlantModel) -> None:
    """Delete ``model`` and its files (committed)."""
    folder = model_folder(model.id)
    db.delete(model)
    db.commit()
    shutil.rmtree(folder, ignore_errors=True)


# --- Colours -----------------------------------------------------------------------
# A recoloured model keeps the colours it was made with in ORIGINAL_COLORS (so
# recolours stack and Reset undoes them all); a remake starts afresh.

def _model_file(model: PlantModel) -> Path:
    """The path of ``model``'s .glb; raises PlantModelError when it isn't ready or is missing."""
    if model.status != "ready" or not model.model_path:
        raise PlantModelError("its 3D model isn't ready yet")
    path = models_root() / model.model_path
    if not path.exists():
        raise PlantModelError("its 3D model file is missing; remake it")
    return path


def colors(model: PlantModel) -> list[dict]:
    """The colours the model's surface is mostly made of."""
    return model_colors.palette(_model_file(model))


def _switch_file(db: Session, model: PlantModel, name: str) -> None:
    """Point the model at a new file (a new name, so the headset doesn't keep a cached copy)."""
    old = models_root() / model.model_path
    model.model_path = f"{model.id}/{name}"
    db.commit()
    old.unlink(missing_ok=True)


def recolor(db: Session, model: PlantModel, from_color: str, to_color: str, tolerance: float = 0.5) -> float:
    """Turn ``from_color`` (and the shades near it) ``to_color``; returns the share
    of the surface that changed."""
    current = _model_file(model)
    source, target = color_hex(from_color, ""), color_hex(to_color, "")
    if not source or not target:
        raise PlantModelError("give both colours as #rrggbb or a colour name")
    name = f"model-{uuid.uuid4().hex[:8]}.glb"
    share = model_colors.recolor(current, current.parent / name, source, target, tolerance)
    if share <= 0:
        raise PlantModelError(f"no part of it is close to {source}; pick one of its colours or widen the match")
    original = model_folder(model.id) / ORIGINAL_COLORS
    if not original.exists():
        shutil.copyfile(current, original)
    _switch_file(db, model, name)
    logger.info(f"🎨 Model {model.id} '{model.name}': {source} → {target} on {share:.0%} of it")
    return share


def reset_colors(db: Session, model: PlantModel) -> None:
    """Back to the colours it was made with."""
    _model_file(model)
    original = model_folder(model.id) / ORIGINAL_COLORS
    if not original.exists():
        return
    name = f"model-{uuid.uuid4().hex[:8]}.glb"
    original.rename(original.parent / name)
    _switch_file(db, model, name)


def _refinish_file(path: Path, solid_back: bool, out: Path) -> float | None:
    """Write ``path`` to ``out`` double-sided and, with ``solid_back``, with a closed back.
    Returns the share of the back covered (0 when none was needed), or None when
    nothing changed and nothing was written."""
    import trimesh

    scene = trimesh.load(str(path), force="scene")
    materials = [getattr(g.visual, "material", None) for g in scene.geometry.values()]
    sided = all(getattr(m, "doubleSided", True) for m in materials if m is not None)
    model_backs.double_sided(scene)
    covered = model_backs.close_back(scene) if solid_back and not model_backs.has_back(scene) else 0.0
    if sided and not covered:
        return None
    out.write_bytes(scene.export(file_type="glb"))
    return covered


def refinish(db: Session, model: PlantModel) -> float | None:
    """Bring a model made before double-sided materials and solid backs up to date (its
    original colours too). Returns the share of its back that was covered, or None when
    it was already up to date."""
    current = _model_file(model)
    solid_back = (
        model.kind == "furniture" and model.provider == "replicate"
        and ReplicateProvider().faces_photo and model_backs.needs_back(model.name)
    )
    original = model_folder(model.id) / ORIGINAL_COLORS
    if original.exists():
        _refinish_file(original, solid_back, original)
    name = f"model-{uuid.uuid4().hex[:8]}.glb"
    covered = _refinish_file(current, solid_back, current.parent / name)
    if covered is not None:
        _switch_file(db, model, name)
    return covered


def is_running(model_id: int) -> bool:
    """Whether model ``model_id``'s job is running in this process."""
    return model_id in _active


def start(model_id: int) -> None:
    """Make the model in the background."""
    _active.add(model_id)
    run_in_background(run_job(model_id), name=f"plant-model-{model_id}")


async def run_job(model_id: int) -> None:
    """Make model ``model_id`` (one job at a time), marking it running meanwhile."""
    _active.add(model_id)
    try:
        async with _lock:
            await _make(model_id)
    finally:
        _active.discard(model_id)


def _update(model_id: int, **fields) -> PlantModel | None:
    """Set ``fields`` on model ``model_id`` in a session of its own. Returns it, or None when it was deleted."""
    with SessionLocal() as db:
        model = db.get(PlantModel, model_id)
        if model is None:
            return None
        for key, value in fields.items():
            setattr(model, key, value)
        db.commit()
        db.refresh(model)
        db.expunge(model)
        return model


async def _make(model_id: int) -> None:
    """Photo (or a drawing of the description) → .glb → normalized, saved on model ``model_id``; failures are recorded on it."""
    provider = get_provider()
    model = _update(model_id, status="generating", error=None, provider=provider.name)
    if model is None:
        return  # deleted while waiting its turn
    folder = model_folder(model_id)
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    try:
        if provider.problem():
            raise PlantModelError(provider.problem())
        if model.image_path:
            image = models_root() / model.image_path
        else:
            image = await image_from_description(
                model.description or model.name, folder / "source.jpg", model.kind or "plant",
            )
            _update(model_id, image_path=f"{model_id}/source.jpg")
        with tempfile.TemporaryDirectory(prefix=f"plant-{model_id}-") as tmp:
            raw = await provider.reconstruct(image, Path(tmp))
            up = (settings.plant_model_up_axis or provider.up_axis).strip().lower()
            name = f"model-{uuid.uuid4().hex[:8]}.glb"
            solid_back = model.kind == "furniture" and provider.faces_photo and model_backs.needs_back(model.name)
            info = await asyncio.to_thread(normalize_glb, raw, folder / name, up, solid_back)
        old = model.model_path
        if _update(model_id, status="ready", model_path=f"{model_id}/{name}", **info) is None:
            shutil.rmtree(folder, ignore_errors=True)
            return
        if old and old != f"{model_id}/{name}":
            (models_root() / old).unlink(missing_ok=True)
        (folder / ORIGINAL_COLORS).unlink(missing_ok=True)  # a remake has its own colours
        logger.info(
            f"🌳 Plant model {model_id} '{model.name}' ready from {provider.name} in "
            f"{time.monotonic() - started:.0f}s ({info['triangles']} triangles)"
        )
    except Exception as e:
        message = str(e) if isinstance(e, PlantModelError) else f"{type(e).__name__}: {e}"
        logger.error(f"❌ Plant model {model_id} failed: {message}", exc_info=not isinstance(e, PlantModelError))
        _update(model_id, status="failed", error=message[:500])

"""Saved room styles, one structure for every kind of room: the API, the furniture and
paint of a room drawn in one, and requests that name one."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import PlantModel
from app.services import room_style_service as rs
from app.services import vr_furniture as vf
from app.services.vr_paint import with_style_paint

engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


@pytest.fixture(autouse=True)
def setup():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.pop(get_db, None)


def _sofa() -> int:
    db = TestingSessionLocal()
    m = PlantModel(kind="furniture", name="Sectional sofa", source="photo", status="ready", model_path="3/m.glb")
    db.add(m)
    db.commit()
    return m.id


# --- The API -------------------------------------------------------------------------

def test_styles_are_made_cleaned_edited_and_deleted():
    sofa = _sofa()
    r = client.post("/api/v1/room-styles", json={"name": " Coastal  living ", "room_type": "Living room", "style": {
        "upholstery": "f2efe6", "accent": "#5b7c99", "wood": "", "wall_color": "#e8efef",
        "accent_wall_color": "#5b7c99", "accent_wall_side": "Back", "cabinet": "#ffffff",
        "items": [{"type": "Sofa", "model_id": sofa}, {"type": "bed", "model_id": sofa}], "bogus": 1}})
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["name"] == "Coastal living" and s["room_type"] == "living"
    assert s["upholstery"] == "#f2efe6" and s["wood"] is None and s["accent_wall_side"] == "back"
    assert s["models"] == {"sofa": sofa, "bed": sofa}
    assert [i["type"] for i in s["items"]] == ["sofa", "bed"]
    assert "bogus" not in s and "cabinet" not in s and "bedding" not in s  # only a living room's fields

    # Names are unique however they are written; the type and models must be real.
    assert client.post("/api/v1/room-styles", json={"name": "coastal living", "room_type": "bedroom"}).status_code == 422
    assert client.post("/api/v1/room-styles", json={"name": "Other", "room_type": "garage"}).status_code == 422
    assert client.post("/api/v1/room-styles", json={"name": "Other"}).status_code == 422
    assert client.post("/api/v1/room-styles", json={"name": "Other", "room_type": "office",
                                                    "style": {"items": [{"type": "desk", "model_id": 999}]}}).status_code == 422

    r = client.put(f"/api/v1/room-styles/{s['id']}", json={"style": {"accent": None, "rug": "#c9bba4"}})
    assert r.json()["accent"] is None and r.json()["rug"] == "#c9bba4" and r.json()["upholstery"] == "#f2efe6"
    assert r.json()["models"] == {"sofa": sofa, "bed": sofa}  # what wasn't sent is kept
    listing = client.get("/api/v1/room-styles").json()
    assert [x["name"] for x in listing["styles"]] == ["Coastal living"]
    assert listing["room_types"] == ["kitchen", "living", "family", "dining", "bedroom", "office", "bathroom"]
    assert listing["item_choices"]["bedroom"][0] == "bed" and listing["defaults"]["bathroom"]["vanity"]
    kitchen_fields = {f["key"]: f for f in listing["fields"]["kitchen"]}
    assert kitchen_fields["door"]["choices"] == ["flat", "shaker", "raised"] and kitchen_fields["crown"]["kind"] == "flag"
    assert all(f["group"] == "paint" or f["key"] != "wall_color" for f in listing["fields"]["living"])

    assert client.delete(f"/api/v1/room-styles/{s['id']}").status_code == 200
    assert client.get("/api/v1/room-styles").json()["styles"] == []
    assert client.delete(f"/api/v1/room-styles/{s['id']}").status_code == 404


def test_a_kitchen_style_has_cabinetry_and_a_change_of_type_keeps_only_that_types_fields():
    r = client.post("/api/v1/room-styles", json={"name": "Farmhouse", "room_type": "Kitchen", "style": {
        "cabinet": "cream", "door": "Shaker", "uppers": "stained glass", "crown": True, "backsplash": "mosaic",
        "wall_color": "#eeeeee", "upholstery": "#123456"}})
    assert r.status_code == 201, r.text
    k = r.json()
    assert k["room_type"] == "kitchen" and k["door"] == "shaker" and k["crown"] is True and k["backsplash"] == "mosaic"
    assert k["uppers"] is None  # a choice that names none of its options is left unset
    assert k["cabinet"].startswith("#") and k["wall_color"] == "#eeeeee" and "upholstery" not in k
    r = client.put(f"/api/v1/room-styles/{k['id']}", json={"room_type": "dining", "style": {"wood": "#5a3f2e"}})
    d = r.json()
    assert d["room_type"] == "dining" and "cabinet" not in d and d["wood"] == "#5a3f2e" and d["wall_color"] == "#eeeeee"


def test_a_deleted_model_is_dropped_from_the_style_houses_use():
    sofa = _sofa()
    client.post("/api/v1/room-styles", json={"name": "Den", "room_type": "family",
                                             "style": {"items": [{"type": "sofa", "model_id": sofa}]}})
    db = TestingSessionLocal()
    assert rs.ready_styles(db)[0]["models"] == {"sofa": sofa}
    db.delete(db.get(PlantModel, sofa))
    db.commit()
    assert rs.ready_styles(db)[0]["models"] == {}


# --- Drawing a room in a style --------------------------------------------------------

ROOM = {"id": 1, "name": "Living Room", "bounds": {"x0": 0.0, "x1": 4.8768, "z0": 0.0, "z1": 4.2672}}
COASTAL = {"id": 1, "name": "Coastal living", "room_type": "living", "upholstery": "#f2efe6", "accent": "#5b7c99",
           "wood": "#c8b28e", "rug": "#d9cdb4", "bedding": None, "vanity": None, "wall_color": "#e8efef",
           "accent_wall_color": "#5b7c99", "accent_wall_side": "back", "ceiling_color": None,
           "items": [{"type": "armchair", "model_id": 4, "count": 1}], "models": {"armchair": 4}}
CHAIR_MODEL = {"id": 4, "name": "Blue armchair", "url": "/plant_models/4/m.glb", "aspect": 1.0, "height_ft": 3.0,
               "turn": 0, "footprint": (0.9, 0.9)}


def _build(items, styles=None, spec_styles=None, models=None):
    spec = {"rooms": {ROOM["name"]: items}}
    if spec_styles is not None:
        spec["styles"] = spec_styles
    return vf.build_furniture(vf.furniture_spec(spec), [ROOM], [], models, styles)


def _mesh(out, kind):
    return next(p["mesh"] for p in out["pieces"] if p["type"] == kind)


def test_a_room_style_colours_the_room_and_puts_in_its_photo_models():
    items = [{"type": "sofa"}, {"type": "coffee table"}, {"type": "rug"}, {"type": "armchair"},
             {"type": "side table", "color": "#222222"}]
    out, notes = _build(items, [COASTAL], {"living room": "coastal LIVING"}, [CHAIR_MODEL])
    assert notes == []
    assert "f2efe6" in _mesh(out, "sofa") and "c8b28e" in _mesh(out, "coffee table") and "d9cdb4" in _mesh(out, "rug")
    assert "222222" in _mesh(out, "side table")  # the plan's own colour wins
    (chair,) = [m for m in out["models"] if m["type"] == "armchair"]
    assert chair["model_id"] == 4

    plain, _ = _build(items)
    assert "f2efe6" not in _mesh(plain, "sofa") and not plain["models"]


def test_a_named_piece_keeps_its_own_colour_and_model():
    out, _ = _build([{"type": "sofa", "name": "navy velvet sofa"}, {"type": "armchair", "name": "grandma's chair"}],
                    [COASTAL], {"Living Room": "Coastal living"}, [CHAIR_MODEL])
    assert "f2efe6" not in _mesh(out, "sofa")
    assert not out["models"]  # a piece the plan names is not swapped for the style's model


def test_an_unknown_style_is_noted():
    _, notes = _build([{"type": "sofa"}], [COASTAL], {"Living Room": "Mid-century"})
    assert notes == ["No room style called 'Mid-century' for Living Room"]


def test_a_styled_room_takes_the_style_paint_where_it_has_none():
    rooms = [{"name": "Living Room", "ceiling_color": "#ffffff"}, {"name": "Den", "wall_color": "#111111"}]
    furniture = {"styles": {"living room": "Coastal living", "Den": "Coastal living"}}
    living, den = with_style_paint(rooms, furniture, [COASTAL])
    assert living["wall_color"] == "#e8efef" and living["ceiling_color"] == "#ffffff"
    assert living["accent_wall"] == {"side": "back", "color": "#5b7c99"}
    assert den["wall_color"] == "#111111"  # its own paint wins
    assert with_style_paint(rooms, None, [COASTAL]) == rooms


# --- The furniture spec and requests --------------------------------------------------

def test_styles_are_merged_renamed_and_pruned():
    spec = vf.furniture_spec({"auto": True, "styles": {" Den ": " Cozy  cabin ", "": "x"}})
    assert spec == {"auto": True, "styles": {"Den": "Cozy cabin"}}
    assert vf.furniture_spec(spec) == spec
    merged = vf.merge_furniture(spec, vf.furniture_spec({"styles": {"den": "", "Office": "Studio"}}))
    assert merged["styles"] == {"Office": "Studio"} and merged["auto"] is True
    assert vf.rename_furniture_rooms(merged, {"office": "Study"})["styles"] == {"Study": "Studio"}
    assert vf.prune_furniture(merged, ["Kitchen"]) == {"auto": True}
    assert vf.summary(merged)["styles"] == {"Office": "Studio"}


STYLES = [{"name": "Cozy cabin", "room_type": "family"}, {"name": "Quiet retreat", "room_type": "bedroom"}]
ROOMS = ["Living Room", "Family Room", "Primary Bedroom", "Bedroom 2", "Kitchen"]


def test_a_style_the_request_names_goes_on_the_room_it_names():
    spec = vf.with_named_room_style(None, "Make the living room Cozy cabin", STYLES, ROOMS)
    assert spec == {"styles": {"Living Room": "Cozy cabin"}}


def test_a_style_with_no_room_named_goes_on_every_room_of_its_kind():
    spec = vf.with_named_room_style({"rooms": {"Kitchen": [{"type": "counter"}]}}, "use quiet retreat", STYLES, ROOMS)
    assert spec["styles"] == {"Primary Bedroom": "Quiet retreat", "Bedroom 2": "Quiet retreat"}
    assert spec["rooms"]["Kitchen"] == [{"type": "counter"}]
    # A family-room style goes on the family room, not every living area.
    assert vf.with_named_room_style(None, "Cozy cabin please", STYLES, ROOMS) == {"styles": {"Family Room": "Cozy cabin"}}


def test_what_the_ai_already_styled_is_left_alone():
    raw = {"styles": {"Bedroom 2": "Quiet retreat"}}
    assert vf.with_named_room_style(raw, "bedrooms in Quiet retreat", STYLES, ROOMS) == raw
    assert vf.with_named_room_style(raw, "add a sofa", STYLES, ROOMS) == raw


def test_a_numbered_room_said_in_words_gets_only_that_room():
    styles = [{"name": "Byron's bedroom", "room_type": "bedroom"}]
    rooms = ["Primary Bedroom", "Bedroom 1", "Bedroom 2"]
    spec = vf.with_named_room_style(None, "use byron's bedroom style for bedroom one", styles, rooms)
    assert spec == {"styles": {"Bedroom 1": "Byron's bedroom"}}
    spec = vf.with_named_room_style(None, "Byrons bedroom in bedroom #2", styles, rooms)
    assert spec == {"styles": {"Bedroom 2": "Byron's bedroom"}}

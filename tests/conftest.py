"""Every test gets its own config home and projects folder, so the suite never
touches a real credentials file or a real project."""
import pytest


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHSTUDIO_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ARCHSTUDIO_PROJECTS", str(tmp_path / "projects"))
    monkeypatch.setenv("STUDIO_NONINTERACTIVE", "1")
    monkeypatch.setenv("STUDIO_RENDER_PRESET", "draft")
    for name in ("STUDIO_PROJECT", "STUDIO_AUDIT_KEY", "STUDIO_OPERATOR_PIN"):
        monkeypatch.delenv(name, raising=False)
    from archstudio import secrets
    secrets.ensure_generated()
    return tmp_path


@pytest.fixture
def project(isolated):
    from archstudio.project import create_project
    return create_project("Test house")


@pytest.fixture
def briefed(project):
    """A project with the required intake answers and the reference room as its model."""
    from archstudio import index, intake
    from archstudio.geometry.model import MODEL_FILE, rect_room_model, save_model
    for key, value in {"project.type": "new-build", "project.description": "Reference room",
                       "project.address": "1 Test Street", "project.country": "France",
                       "brief.spaces": "One room, 20 m2", "outputs.stage": "concept",
                       "site.latitude": "48.8566", "site.longitude": "2.3522"}.items():
        intake.set_answer(project, key, value)
    save_model(project, rect_room_model())
    index.register(project, MODEL_FILE, actor="concept-designer")
    return project

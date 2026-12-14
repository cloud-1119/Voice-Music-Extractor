from pathlib import Path

from app import paths


def test_work_root_uses_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.work_root() == tmp_path / "VoiceMusicExtractor" / "work"
    assert paths.log_path() == tmp_path / "VoiceMusicExtractor" / "app.log"


def test_work_root_without_localappdata(monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert paths.work_root() == Path.home() / "AppData" / "Local" / "VoiceMusicExtractor" / "work"


def test_resource_dir_from_source():
    assert (paths.resource_dir() / "app" / "paths.py").is_file()


def test_configure_bundled_model_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(paths.sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    paths.configure_bundled_model()
    assert paths.os.environ["HF_HUB_CACHE"] == str(tmp_path / "models" / "hf")
    assert paths.os.environ["HF_HUB_OFFLINE"] == "1"


def test_configure_bundled_model_from_source(monkeypatch):
    monkeypatch.delattr(paths.sys, "frozen", raising=False)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    paths.configure_bundled_model()
    assert "HF_HUB_CACHE" not in paths.os.environ and "HF_HUB_OFFLINE" not in paths.os.environ


def test_resource_dir_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(paths.sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.resource_dir() == tmp_path

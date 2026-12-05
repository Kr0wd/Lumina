"""Windows launch scripts and docs: read, not run, because running them would stop LUMINA."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent


def _text(name):
    return (ROOT / name).read_text(encoding="utf-8")


def _force_kills(text):
    return [line for line in text.splitlines()
            if "taskkill" in line.lower()
            and not line.lstrip().lower().startswith(("rem", "::", "echo"))]


def test_no_script_kills_every_pythonw():
    for name in ("stop_windows.bat", "scripts/build_windows.bat", "scripts/stop_lumina.bat"):
        for line in _force_kills(_text(name)):
            assert "pythonw" not in line.lower(), f"{name}: {line}"


def test_force_kill_is_only_a_fallback_after_a_graceful_stop():
    text = _text("scripts/stop_lumina.bat")
    kills = _force_kills(text)
    assert kills and all(re.search(r"/im\s+LUMINA\.exe", k, re.I) for k in kills)
    assert text.index("--stop") < text.lower().index("taskkill")
    assert "errorlevel" in text.lower()


def test_build_and_stop_scripts_share_the_graceful_stop():
    assert "stop_lumina.bat" in _text("stop_windows.bat")
    build = _text("scripts/build_windows.bat")
    assert "stop_lumina.bat" in build
    assert not _force_kills(build) and not _force_kills(_text("stop_windows.bat"))


def test_background_launcher_does_not_silently_prefer_a_stale_exe():
    text = _text("run_windows_background.vbs")
    assert "DateLastModified" in text
    assert "Popup" in text


def test_setup_doc_matches_the_code():
    import tray_app

    doc = _text("WINDOWS_SETUP.md")
    assert f"{tray_app.LOG_MAX_BYTES // (1024 * 1024)} MB" in doc
    assert "15 MB" not in doc
    assert "--stop" in doc
    assert "taskkill /f /im pythonw.exe" not in doc
    assert re.search(r"left-click[^\n]*power", doc, re.I)


def test_public_docs_describe_wled_ddp_as_the_output():
    for name in ("README.md", "SYSTEM_ARCHITECTURE.md"):
        doc = _text(name)
        assert "WLED" in doc and "DDP" in doc, name
        assert "LEDDMX" not in doc, name


def test_acceptance_doc_is_honest_about_evidence():
    doc = _text("docs/acceptance/2026-lumina-hardware.md")
    assert "400 ms" in doc and "300 ms" not in doc
    assert "Evidence status (branch review)" in doc
    assert "T14" in doc and "not complete" in doc.lower()


def _spec_hiddenimports():
    import ast
    names = []
    for node in ast.walk(ast.parse(_text("lumina.spec"))):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(target, ast.Name) and target.id == "hiddenimports" \
                    and isinstance(node.value, ast.List):
                names += [e.value for e in node.value.elts if isinstance(e, ast.Constant)]
    return set(names)


def test_every_split_effect_module_is_a_hidden_import():
    """engine/effects.py merges the fx_* modules at import time; a frozen build must ship them."""
    hidden = _spec_hiddenimports()
    fx = sorted(f"engine.{p.stem}" for p in (ROOT / "engine").glob("fx_*.py"))
    assert len(fx) >= 4
    missing = [m for m in fx if m not in hidden]
    assert not missing, f"lumina.spec hiddenimports lacks {missing}"


def test_split_effect_modules_are_imported_statically():
    """No importlib indirection: PyInstaller's analysis must be able to see the fx_* imports."""
    src = _text("engine/effects.py")
    assert "import_module" not in src
    for name in ("fx_rivers", "fx_beat", "fx_ambient"):
        assert re.search(rf"from engine import [^\n]*\b{name}\b|import engine\.{name}\b", src), name


def test_installer_stops_a_running_lumina_before_copying_files():
    iss = _text("scripts/installer.iss")
    body = iss[iss.index("function PrepareToInstall"):]
    assert body.index("--stop") < body.index("taskkill.exe")     # graceful first, force only after

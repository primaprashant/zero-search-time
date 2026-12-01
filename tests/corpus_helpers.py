"""Shared test helper: copy a fixture corpus to tmp, build its index.json, point app.corpus at it."""
import importlib.util
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(ROOT))


def load_build_index():
    spec = importlib.util.spec_from_file_location("build_index", ROOT / "scripts" / "build_index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_corpus(tmp_path: Path, name: str = "corpus_basic", build: bool = True) -> Path:
    """tmp_path/corpus = copy of tests/fixtures/<name>; with build=True also writes index.json."""
    dst = tmp_path / "corpus"
    shutil.copytree(FIXTURES / name, dst)
    if build:
        assert load_build_index().main(["--corpus", str(dst)]) == 0
    return dst


os.environ.setdefault("SEARCH_BACKEND", "stub")

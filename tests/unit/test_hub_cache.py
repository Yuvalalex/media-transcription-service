from __future__ import annotations

from pathlib import Path

import pytest

from app.engines import hub_cache_size_mb


def test_missing_cache_dir_is_zero_mb(tmp_path: Path) -> None:
    assert hub_cache_size_mb(tmp_path / "nope") == 0


def test_empty_cache_dir_is_zero_mb(tmp_path: Path) -> None:
    assert hub_cache_size_mb(tmp_path) == 0


def test_cache_size_sums_nested_files_in_mb(tmp_path: Path) -> None:
    (tmp_path / "models--a" / "blobs").mkdir(parents=True)
    (tmp_path / "models--a" / "blobs" / "x").write_bytes(b"0" * 3 * 1024 * 1024)
    (tmp_path / "y.part").write_bytes(b"0" * 2 * 1024 * 1024)

    assert hub_cache_size_mb(tmp_path) == 5


def test_snapshot_symlinks_are_not_counted_twice(tmp_path: Path) -> None:
    blob = tmp_path / "models--a" / "blobs" / "x"
    snapshot = tmp_path / "models--a" / "snapshots" / "rev" / "model.bin"
    blob.parent.mkdir(parents=True)
    snapshot.parent.mkdir(parents=True)
    blob.write_bytes(b"0" * 3 * 1024 * 1024)
    snapshot.symlink_to(blob)

    assert hub_cache_size_mb(tmp_path) == 3


def test_cache_size_defaults_to_the_hugging_face_hub_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "blob").write_bytes(b"0" * 4 * 1024 * 1024)
    monkeypatch.setattr("huggingface_hub.constants.HF_HUB_CACHE", str(tmp_path))

    assert hub_cache_size_mb() == 4

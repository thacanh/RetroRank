from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

from app.benchmark.storage import (
    ArtifactError,
    acquire,
    extract_member,
    load_manifest,
    verify_archive,
)


def asset_for(path):
    prototype = load_manifest("0.1.0").assets[0]
    return replace(
        prototype,
        filename=path.name,
        sha256=sha256(path.read_bytes()).hexdigest(),
        size_bytes=path.stat().st_size,
    )


def example_zip(path: Path, *members: str):
    with ZipFile(path, "w") as archive:
        for name in members:
            archive.writestr(name, "release metadata")
    return asset_for(path)


def test_offline_cache_is_verified_reused_and_recovers(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    source = inbox / "test.zip"
    asset = example_zip(source, "member.txt")
    cache, observed = acquire(asset, tmp_path / "store", inbox, online=False)
    assert observed == asset.sha256 and cache.read_bytes() == source.read_bytes()
    timestamp = cache.stat().st_mtime_ns
    assert acquire(asset, tmp_path / "store", tmp_path / "absent", online=False) == (
        cache,
        observed,
    )
    assert cache.stat().st_mtime_ns == timestamp
    cache.write_bytes(b"broken copy")
    with pytest.raises(ArtifactError, match="CHECKSUM_MISMATCH"):
        acquire(asset, tmp_path / "store", tmp_path / "absent", online=False)
    assert acquire(asset, tmp_path / "store", inbox, online=False) == (cache, observed)
    assert verify_archive(cache, asset) == observed


def test_missing_hash_invalid_and_version_mismatch(tmp_path):
    path = tmp_path / "invalid.zip"
    path.write_bytes(b"invalid zip")
    asset = asset_for(path)
    with pytest.raises(ArtifactError, match="ARCHIVE_INVALID"):
        verify_archive(path, asset)
    with pytest.raises(ArtifactError, match="CHECKSUM_MISMATCH"):
        verify_archive(path, replace(asset, sha256="0" * 64))
    with pytest.raises(ArtifactError, match="MISSING_ARTIFACT"):
        acquire(asset, tmp_path / "store", tmp_path / "absent", online=False)
    with pytest.raises(ArtifactError, match="VERSION_MISMATCH"):
        load_manifest("unregistered")


@pytest.mark.parametrize(
    ("members", "code"),
    [
        (("../outside.txt",), "ARCHIVE_UNSAFE_PATH"),
        (("CON.txt",), "ARCHIVE_UNSAFE_PATH"),
        (("release.txt", "RELEASE.txt"), "ARCHIVE_DUPLICATE_PATH"),
        (("data.txt", "data.txt/report.csv"), "ARCHIVE_PATH_COLLISION"),
    ],
)
def test_invalid_member_paths_are_rejected(tmp_path, members, code):
    path = tmp_path / "archive.zip"
    asset = example_zip(path, *members)
    with pytest.raises(ArtifactError, match=code):
        verify_archive(path, asset)


def test_extract_member_fails_closed_and_publishes_verified_bytes(tmp_path):
    archive_path = tmp_path / "test.zip"
    example_zip(archive_path, "folder/report.txt")
    target = tmp_path / "report.txt"
    with ZipFile(archive_path) as archive:
        with pytest.raises(ArtifactError, match="MEMBER_CHECKSUM_MISMATCH"):
            extract_member(archive, "folder/report.txt", target, "0" * 64, 100)
        assert not target.exists()
        extract_member(
            archive, "folder/report.txt", target, sha256(b"release metadata").hexdigest(), 100
        )
    assert target.read_bytes() == b"release metadata"

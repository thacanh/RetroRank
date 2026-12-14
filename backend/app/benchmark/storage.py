import hashlib
import json
import ntpath
import os
import re
import shutil
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile

LOCK_PATH = Path(__file__).with_name("manifest.json")
CHUNK = 1024 * 1024
MAX_EXPANDED = 12 * 1024**3
_NAME = re.compile(r"[a-zA-Z0-9_-]+\.[a-zA-Z0-9]+")


class ArtifactError(Exception):
    def __init__(self, code: str, observed: str | None = None):
        super().__init__(code)
        self.code = code
        self.observed = observed


@dataclass(frozen=True)
class Asset:
    id: str
    category: str
    filename: str
    size_bytes: int
    sha256: str
    license: str
    required: bool
    url: str

    @property
    def key(self) -> str:
        return f"sha256/{self.sha256}/{self.filename}"


@dataclass(frozen=True)
class Manifest:
    release: str
    dataset: str
    doi: str
    git_commit: str
    compared_cap: int
    assets: tuple[Asset, ...]
    sha256: str


def trusted_url(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.netloc == "zenodo.org"
        and parsed.path.startswith("/api/records/24017777/files/")
    )


def load_manifest(version: str) -> Manifest:
    raw = LOCK_PATH.read_bytes()
    document = json.loads(raw)
    if version != document["release"]:
        raise ArtifactError("VERSION_MISMATCH")
    files = tuple(Asset(**entry) for entry in document.pop("artifacts"))
    if len({asset.id for asset in files}) != len(files) or len(
        {asset.filename for asset in files}
    ) != len(files):
        raise ArtifactError("MANIFEST_INVALID")
    for asset in files:
        if not _NAME.fullmatch(asset.filename) or not re.fullmatch(r"[a-f0-9]{64}", asset.sha256):
            raise ArtifactError("MANIFEST_INVALID")
        if not trusted_url(asset.url) or asset.size_bytes <= 0 or not asset.license:
            raise ArtifactError("MANIFEST_INVALID")
    return Manifest(**document, assets=files, sha256=hashlib.sha256(raw).hexdigest())


def verify_file(path: Path, asset: Asset) -> str:
    if not path.is_file():
        raise ArtifactError("MISSING_ARTIFACT")
    with path.open("rb") as file:
        observed = hashlib.file_digest(file, "sha256").hexdigest()
    if path.stat().st_size != asset.size_bytes or observed != asset.sha256:
        raise ArtifactError("CHECKSUM_MISMATCH", observed)
    return observed


class PinnedRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not trusted_url(newurl):
            raise ArtifactError("DOWNLOAD_SOURCE_REJECTED")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(asset: Asset, partial: Path) -> None:
    if not trusted_url(asset.url):
        raise ArtifactError("DOWNLOAD_SOURCE_REJECTED")
    offset = partial.stat().st_size if partial.is_file() else 0
    if offset >= asset.size_bytes:
        if offset == asset.size_bytes:
            try:
                verify_file(partial, asset)
                return
            except ArtifactError:
                pass
        offset = 0
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    try:
        with build_opener(PinnedRedirects()).open(
            Request(asset.url, headers=headers), timeout=30
        ) as response:
            resumed = response.status == 206
            if resumed and (
                not offset
                or response.headers.get("Content-Range")
                != f"bytes {offset}-{asset.size_bytes - 1}/{asset.size_bytes}"
            ):
                raise ArtifactError("DOWNLOAD_RANGE_INVALID")
            size = offset if resumed else 0
            with partial.open("ab" if resumed else "wb") as target:
                while chunk := response.read(CHUNK):
                    size += len(chunk)
                    if size > asset.size_bytes:
                        raise ArtifactError("DOWNLOAD_SIZE_INVALID")
                    target.write(chunk)
    except (OSError, URLError) as exc:
        raise ArtifactError("DOWNLOAD_INTERRUPTED") from exc


def safe_members(archive: ZipFile) -> None:
    seen: dict[str, bool] = {}
    expanded = 0
    for entry in archive.infolist():
        raw = entry.filename.removesuffix("/")
        path = PurePosixPath(raw)
        mode = stat.S_IFMT(entry.external_attr >> 16)
        parts = raw.split("/")
        if (
            path.is_absolute()
            or not raw
            or any(part in {"", ".", ".."} for part in parts)
            or "\\" in raw
            or any(ord(char) < 32 for char in raw)
            or any(part.rstrip(" .") != part or ntpath.isreserved(part) for part in parts)
            or mode not in {0, stat.S_IFREG, stat.S_IFDIR}
            or entry.flag_bits & 1
        ):
            raise ArtifactError("ARCHIVE_UNSAFE_PATH")
        key = unicodedata.normalize("NFC", raw).casefold()
        if key in seen:
            raise ArtifactError("ARCHIVE_DUPLICATE_PATH")
        seen[key] = entry.is_dir()
        expanded += entry.file_size
        if expanded > MAX_EXPANDED or entry.file_size > 2000 * max(entry.compress_size, 1):
            raise ArtifactError("ARCHIVE_LIMIT")
    if not seen:
        raise ArtifactError("ARCHIVE_INVALID")
    for key in seen:
        parts = key.split("/")
        if any(seen.get("/".join(parts[:i])) is False for i in range(1, len(parts))):
            raise ArtifactError("ARCHIVE_PATH_COLLISION")


def verify_archive(path: Path, asset: Asset) -> str:
    observed = verify_file(path, asset)
    try:
        with ZipFile(path) as archive:
            safe_members(archive)
    except BadZipFile as exc:
        raise ArtifactError("ARCHIVE_INVALID", observed) from exc
    return observed


def acquire(asset: Asset, root: Path, inbox: Path, *, online: bool) -> tuple[Path, str]:
    target = root / asset.key
    source = inbox / asset.filename
    if target.exists():
        try:
            return target, verify_archive(target, asset)
        except ArtifactError:
            if not source.is_file() and not online:
                raise
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial")
    if source.is_file():
        observed = verify_archive(source, asset)
        with source.open("rb") as reader, partial.open("wb") as writer:
            shutil.copyfileobj(reader, writer, CHUNK)
        verify_file(partial, asset)
    elif online:
        download(asset, partial)
        observed = verify_archive(partial, asset)
    else:
        raise ArtifactError("MISSING_ARTIFACT")
    os.replace(partial, target)
    return target, observed


def extract_member(
    archive: ZipFile, member: str, output: Path, expected: str, max_bytes: int
) -> None:
    safe_members(archive)
    info = archive.getinfo(member)
    if info.is_dir() or info.file_size > max_bytes:
        raise ArtifactError("ARCHIVE_LIMIT")
    digest = hashlib.sha256()
    with NamedTemporaryFile(dir=output.parent, delete=False) as staging:
        temporary = Path(staging.name)
        try:
            with archive.open(info) as source:
                while chunk := source.read(CHUNK):
                    digest.update(chunk)
                    staging.write(chunk)
            staging.close()
            if digest.hexdigest() != expected:
                raise ArtifactError("MEMBER_CHECKSUM_MISMATCH")
            os.replace(temporary, output)
        finally:
            temporary.unlink(missing_ok=True)

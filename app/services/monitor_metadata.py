"""Copy recognized 115 metadata next to STRMs created by a monitor scan."""

import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests

from ..http_utils import proxy_for_115_url
from ..providers.pan115 import resolve_115_download_info

MAX_METADATA_BYTES = 16 * 1024 * 1024
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ARTWORK = {
    "poster", "fanart", "backdrop", "background", "folder", "thumb",
    "banner", "landscape", "clearlogo", "clearart", "discart",
}


def metadata_targets(items, videos, output_dir, root):
    """Match only sidecars with a known role or an unambiguous video name."""
    candidates = {}
    for video, target in videos:
        for name in (video.casefold(), Path(video).stem.casefold()):
            candidates.setdefault(name, set()).add(Path(target))
    targets = {}
    root = Path(root).resolve()
    output_dir = Path(output_dir)
    has_show_sidecar = any(
        not item.get("is_dir") and str(item.get("name") or "").casefold() == "tvshow.nfo"
        for item in items
    )
    if not videos and not has_show_sidecar:
        return {}
    if not output_dir.resolve().is_relative_to(root):
        return {}
    for item in items:
        name = str(item.get("name") or "")
        file_id = str(item.get("fid") or item.get("id") or "")
        if (item.get("is_dir") or not file_id.isdecimal() or "/" in name or "\\" in name
                or not 0 < int(item.get("size") or 0) <= MAX_METADATA_BYTES):
            continue
        source = Path(name)
        ext, stem = source.suffix.lower(), source.stem.casefold()
        output = None
        if ext == ".nfo":
            matches = candidates.get(stem, set())
            if len(matches) == 1:
                output = next(iter(matches)).with_suffix(ext)
            elif (stem in {"tvshow", "season"} and not matches) or (
                stem == "movie" and len(videos) == 1 and not matches
            ):
                output = output_dir / (stem + ext)
        elif ext in IMAGE_EXTENSIONS:
            video_stem, _, role = stem.rpartition("-")
            matches = candidates.get(video_stem, set())
            if role in ARTWORK and len(matches) == 1:
                video = next(iter(matches))
                output = video.with_name(video.stem + "-" + role + ext)
            elif stem in ARTWORK and (len(videos) == 1 or has_show_sidecar):
                output = output_dir / (stem + ext)
        if output is not None:
            targets.setdefault(output, []).append(item)
    return {target: entries[0] for target, entries in targets.items() if len(entries) == 1}


def copy_metadata_file(cookie, item, target):
    """Publish a complete file atomically, without replacing an existing file."""
    if os.path.lexists(target):
        return False
    file_id = str(item.get("fid") or item["id"])
    size = int(item["size"])
    info = resolve_115_download_info(cookie, file_id)
    url = str(info.get("url") or "")
    if urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise ValueError("元数据下载地址无效")
    target.parent.mkdir(parents=True, exist_ok=True)
    proxy = proxy_for_115_url(url) or os.environ.get("MH_115_METADATA_PROXY", "").strip()
    temp_path = None
    try:
        with requests.get(
            url, headers=info.get("headers") or {}, timeout=(8, 15),
            proxies={"https": proxy} if proxy else None,
            stream=True, allow_redirects=False,
        ) as response:
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("元数据下载未返回完整文件")
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".metadata-", delete=False) as tmp:
                temp_path = Path(tmp.name)
                written = 0
                for chunk in response.iter_content(64 * 1024):
                    written += len(chunk)
                    if written > min(size, MAX_METADATA_BYTES):
                        raise ValueError("元数据响应超过文件大小")
                    tmp.write(chunk)
                if written != size:
                    raise ValueError("元数据响应不完整")
        if target.suffix == ".nfo" and ElementTree.parse(temp_path).getroot().tag.lower() not in {
            "movie", "tvshow", "episodedetails", "season", "musicvideo",
        }:
            raise ValueError("NFO 根元素类型无效")
        temp_path.chmod(0o644)
        try:
            os.link(temp_path, target)
        except FileExistsError:
            return False
        return True
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

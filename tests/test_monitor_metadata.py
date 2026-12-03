import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.services.monitor_metadata import copy_metadata_file, metadata_targets


class MonitorMetadataTests(unittest.TestCase):
    def item(self, name, fid="123", size=100):
        return {"name": name, "fid": fid, "size": size}

    def test_stem_matches_existing_strm_naming(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            targets = metadata_targets(
                [self.item("Movie.nfo"), self.item("Movie-poster.jpg", "2"), self.item("random.png", "3")],
                [("Movie.mkv", root / "Movie.mkv.strm")], root, root,
            )
        self.assertEqual({p.name for p in targets}, {"Movie.mkv.nfo", "Movie.mkv-poster.jpg"})

    def test_unqualified_metadata_does_not_attach_to_multiple_movies(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(metadata_targets(
                [self.item("movie.nfo"), self.item("poster.jpg", "2")],
                [("A.mkv", root / "A.mkv.strm"), ("B.mkv", root / "B.mkv.strm")], root, root,
            ), {})

    def test_show_folder_without_video_can_supply_show_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            targets = metadata_targets(
                [self.item("tvshow.nfo"), self.item("poster.jpg", "2")],
                [], root / "Show", root,
            )
        self.assertEqual({p.name for p in targets}, {"tvshow.nfo", "poster.jpg"})

    @patch("app.services.monitor_metadata.requests.get")
    @patch("app.services.monitor_metadata.resolve_115_download_info")
    def test_copy_checks_size_and_does_not_replace_existing_nfo(self, resolve, get):
        data = b"<movie><title>Example</title></movie>"
        resolve.return_value = {"url": "https://example.test/file", "headers": {}}
        response = MagicMock(status_code=200)
        response.iter_content.return_value = [data]
        get.return_value.__enter__.return_value = response
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "movie.nfo"
            with self.assertRaisesRegex(ValueError, "不完整"):
                copy_metadata_file("test", self.item("movie.nfo", size=len(data) + 1), target)
            self.assertFalse(target.exists())
            self.assertFalse(list(Path(folder).iterdir()))
            self.assertTrue(copy_metadata_file("test", self.item("movie.nfo", size=len(data)), target))
            self.assertEqual(target.read_bytes(), data)
            self.assertFalse(copy_metadata_file("test", self.item("movie.nfo", size=len(data)), target))
        self.assertEqual(get.call_count, 2)

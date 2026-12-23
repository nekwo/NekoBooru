"""Taking out of a file what it says about itself, and nothing else."""
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageCms, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

PLACE = "Behind the old mill"
XMP = f'<x:xmpmeta xmlns:x="adobe:ns:meta/">{PLACE}</x:xmpmeta>'.encode()


def noise(count=1):
    return [Image.effect_noise((48, 32), 50 + index).convert("RGB") for index in range(count)]


def saved(kind, *frames, **options) -> bytes:
    content = io.BytesIO()
    more = {"save_all": True, "append_images": frames[1:]} if len(frames) > 1 else {}
    frames[0].save(content, kind, **more, **options)
    return content.getvalue()


def as_shown(path):
    with Image.open(path) as img:
        frames = []
        for index in range(getattr(img, "n_frames", 1)):
            img.seek(index)
            frames.append((img.convert("RGBA").tobytes(), img.info.get("duration")))
        img.seek(0)
        return frames, img.getexif().get(0x0112, 1), img.info.get("icc_profile"), img.info.get("loop")


class MetadataTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def _cleaned(self, source: Path) -> Path:
        from app.media import write_without_metadata

        targets = [source.with_name(f"{count}{source.suffix}") for count in ("first", "second")]
        for target in targets:
            write_without_metadata(source, target, source.suffix)
        self.assertEqual(*(target.read_bytes() for target in targets))  # or a second upload were no duplicate
        return targets[0]

    def test_a_picture_looks_the_same_and_says_nothing(self):
        turned = Image.Exif()
        turned[0x0112] = 6
        turned.get_ifd(0x8825)[29] = PLACE
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        text = PngImagePlugin.PngInfo()
        text.add_text("parameters", PLACE)
        still, frames = noise(), noise(3)
        gif = saved("GIF", *frames, loop=0, duration=[50, 60, 70], comment=PLACE.encode())
        photo = {"exif": turned, "icc_profile": profile}
        for name, content in {
            # Phones put more files behind the picture, such as the seconds around it.
            "photo.jpg": saved("JPEG", *still, **photo, xmp=XMP, comment=PLACE.encode()) + b"\xff\xd8" + PLACE.encode(),
            "progressive.jpg": saved("JPEG", *still, progressive=True, comment=PLACE.encode()),
            "photo.png": saved("PNG", *still, **photo, pnginfo=text),
            "moving.png": saved("PNG", *frames, loop=2, duration=70, pnginfo=text),
            "photo.webp": saved("WEBP", *still, **photo, xmp=XMP),
            "moving.webp": saved("WEBP", *frames, loop=2, duration=70, xmp=XMP),
            "moving.gif": gif,
        }.items():
            with self.subTest(name=name):
                source = self.folder / name
                source.write_bytes(content)
                self.assertIn(PLACE.encode(), content)
                cleaned = self._cleaned(source)
                self.assertNotIn(PLACE.encode(), cleaned.read_bytes())
                self.assertEqual(as_shown(cleaned), as_shown(source))

    def test_a_thumbnail_says_nothing(self):
        from app.media import create_thumbnail

        text = PngImagePlugin.PngInfo()
        text.add_text("comment", PLACE)
        for name, content in {
            "photo.jpg": saved("JPEG", *noise(), comment=PLACE.encode()),
            "photo.png": saved("PNG", *noise(), pnginfo=text),
        }.items():
            with self.subTest(name=name):
                source, thumb = self.folder / name, self.folder / "thumb.jpg"
                source.write_bytes(content)
                self.assertTrue(create_thumbnail(source, thumb, source.suffix))
                self.assertNotIn(PLACE.encode(), thumb.read_bytes())

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_a_video_plays_the_same_and_says_nothing(self):
        from app.media import get_video_info

        def ffmpeg(*arguments):
            return subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, arguments)], check=True, capture_output=True).stdout

        chapters = self.folder / "chapters.txt"
        chapters.write_text(
            f";FFMETADATA1\nlocation={PLACE}\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=500\ntitle={PLACE}\n"
        )
        spoken = self.folder / "spoken.srt"
        spoken.write_text(f"1\n00:00:00,000 --> 00:00:00,900\n{PLACE}\n")
        note = f"h264_metadata=sei_user_data=086f3693b7b34f2c965321492feee5b8+{PLACE}"
        for name, codec, subtitles, notes in (
            ("clip.mp4", "libx264", "mov_text", ("-bsf:v", note)),
            ("clip.webm", "libvpx", "webvtt", ()),
        ):
            with self.subTest(name=name):
                flat, source = self.folder / f"flat-{name}", self.folder / name
                ffmpeg("-f", "lavfi", "-i", "testsrc=size=96x64:rate=10:duration=1", "-i", chapters, "-map_metadata", "1",
                       "-metadata:s:v", f"title={PLACE}", "-c:v", codec, "-pix_fmt", "yuv420p", flat)
                ffmpeg("-display_rotation", "90", "-i", flat, "-i", spoken, "-c", "copy", "-c:s", subtitles, *notes, source)
                self.assertIn(PLACE.encode(), source.read_bytes())
                cleaned = self._cleaned(source)
                self.assertNotIn(PLACE.encode(), cleaned.read_bytes())
                before, after = get_video_info(source), get_video_info(cleaned)
                self.assertEqual((after["rotation"], after["streams"]), (before["rotation"], 1))
                self.assertEqual(*(ffmpeg("-i", path, "-map", "0:v", "-f", "md5", "-") for path in (source, cleaned)))

    def test_a_damaged_file_is_refused_rather_than_passed_on(self):
        from app.media import MediaRefused, write_without_metadata

        broken = self.folder / "broken.jpg"
        whole = saved("JPEG", *noise())
        broken.write_bytes(whole[:-2] + b"\xff\xfe\xff\xff" + PLACE.encode())
        with self.assertRaises(MediaRefused):
            write_without_metadata(broken, self.folder / "out.jpg", ".jpg")


if __name__ == "__main__":
    unittest.main()

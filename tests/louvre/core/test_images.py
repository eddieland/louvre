"""Images held to their formats' structure: whole files are taken, and a file cut short or broken is refused."""

import contextlib
import re
import struct
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Final

import pytest
from hypothesis import given
from hypothesis import strategies as st

from louvre.core import images
from louvre.core.images import ImageError

#: Small images of each format, written by encoders: Pillow's, and ImageMagick's for the 16-bit and interlaced PNGs.
FIXTURES: Final = Path(__file__).parents[2] / "fixtures" / "images"
#: How each fixture's format is checked, by its suffix.
CHECKS: Final[dict[str, Callable[[bytes], None]]] = {
    ".png": images.png,
    ".jpg": images.jpeg,
    ".gif": images.gif,
    ".webp": images.webp,
}
#: Every fixture.
WHOLE: Final = sorted(FIXTURES.iterdir())


def fixture(name: str) -> bytes:
    """Read the fixture named `name`.

    Returns:
        Its bytes.
    """
    return (FIXTURES / name).read_bytes()


def chunk(name: bytes, body: bytes) -> bytes:
    """Write a PNG chunk, with its checksum.

    Returns:
        The chunk.
    """
    return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))


def png(width: int, height: int, pixels: bytes) -> bytes:
    """Write an 8-bit grayscale PNG of `width` by `height`, whose pixel data, filters and all, inflates to `pixels`.

    Returns:
        The PNG.
    """
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return images.PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


def refused(check: Callable[[bytes], None], data: bytes, says: str) -> None:
    """Hold `check` to refusing `data`, saying `says`."""
    with pytest.raises(ImageError, match=re.escape(says)):
        check(data)


@pytest.mark.parametrize("path", WHOLE, ids=lambda path: path.name)
def test_a_whole_image_of_each_format_is_taken(path: Path) -> None:
    CHECKS[path.suffix](path.read_bytes())


@pytest.mark.parametrize("path", WHOLE, ids=lambda path: path.name)
def test_an_image_cut_short_anywhere_is_refused(path: Path) -> None:
    data = path.read_bytes()
    for end in range(len(data)):
        with pytest.raises(ImageError):
            CHECKS[path.suffix](data[:end])


def test_a_png_with_a_broken_checksum_is_refused() -> None:
    data = bytearray(fixture("rgb.png"))
    data[-1] ^= 1  # The last byte of IEND's checksum.

    refused(images.png, bytes(data), "its IEND chunk's checksum is wrong")


@pytest.mark.parametrize(
    ("data", "says"),
    [
        (png(2, 2, b"\x00\x01\x02\x00\x03"), "its pixel data is cut short"),
        (png(2, 2, b"\x00\x01\x02\x00\x03\x04\x05"), "runs past the size its header says"),
        (png(2, 2, b"\x00\x01\x02\x07\x03\x04"), "begins with a filter PNG does not know"),
        (png(100_000, 100_000, b""), "would take more than"),
        (images.PNG_SIGNATURE + chunk(b"IHDR", b"short") + chunk(b"IEND", b""), "its IHDR chunk is not 13 bytes"),
        (
            images.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)) + chunk(b"IEND", b""),
            "it has no IDAT chunk",
        ),
        (
            images.PNG_SIGNATURE
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 3, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x00"))
            + chunk(b"IEND", b""),
            "has no PLTE chunk",
        ),
        (
            images.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 3, 0, 0, 0, 0)) + chunk(b"IEND", b""),
            "are not a pair PNG knows",
        ),
        (
            images.PNG_SIGNATURE
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", b"not zlib")
            + chunk(b"IEND", b""),
            "its pixel data is not zlib's",
        ),
    ],
)
def test_a_png_whose_parts_do_not_add_up_is_refused(data: bytes, says: str) -> None:
    refused(images.png, data, says)


def test_a_png_whose_pixel_data_adds_up_is_taken() -> None:
    images.png(png(2, 2, b"\x00\x01\x02\x04\x03\x04"))


def test_a_jpeg_without_a_scan_or_a_frame_is_refused() -> None:
    data = fixture("baseline.jpg")
    scan = data.index(b"\xff\xda")

    refused(images.jpeg, data[:scan] + b"\xff\xd9", "it has no scan")
    refused(images.jpeg, b"\xff\xd8" + data[scan:], "it has a scan before its frame")


def test_a_gif_without_an_image_is_refused() -> None:
    data = fixture("still.gif")
    screen = 13 + 3 * 2 ** ((data[10] & 0x07) + 1)  # The header, the screen's descriptor, and its color table.

    refused(images.gif, data[:screen] + b"\x3b", "it has no image")
    refused(images.gif, data[:screen] + b"\x99\x3b", "a block it does not know")


def test_a_webp_without_an_image_a_decoder_knows_is_refused() -> None:
    lossy = bytearray(fixture("lossy.webp"))
    lossy[23] ^= 0xFF  # The first byte of VP8's start code.
    unknown = fixture("lossy.webp").replace(b"VP8 ", b"XYZ ")

    refused(images.webp, bytes(lossy), "does not begin as a key frame does")
    refused(images.webp, unknown, "is not one a WebP begins with")


@pytest.mark.parametrize("path", WHOLE, ids=lambda path: path.name)
@given(st.binary(max_size=64))
def test_any_bytes_after_a_formats_beginning_are_refused_or_taken_without_raising_else(
    path: Path,
    tail: bytes,
) -> None:
    data = path.read_bytes()
    with contextlib.suppress(ImageError):
        CHECKS[path.suffix](data[:16] + tail)

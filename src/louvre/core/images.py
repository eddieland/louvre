"""Hold an image file to its format's structure, not only its first bytes (louvre.core.files).

A version carries no image a browser cannot draw. Each format is walked as a decoder reads it: PNG's chunks with their
checksums, and its pixel data inflated to the length its header says, every scanline led by a filter a decoder knows;
JPEG's segments, a frame and a scan before the end; GIF's blocks, an image before the trailer; and WebP's chunks,
with a VP8, VP8L, or animation inside. It decodes no pixels past PNG's inflate, so a file it passes may still hold a
picture that is not the one meant, but never one cut short, with a broken checksum, or whose parts do not add up.
"""

import struct
import zlib
from collections.abc import Iterator, Sequence
from typing import Final

#: How a PNG begins.
PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
#: The most bytes a PNG's pixel data may inflate to: a picture of 64 million RGBA pixels. A file over it is refused,
#: as no page needs one, and inflating it would cost the publish seconds.
MAX_PIXEL_BYTES: Final = 256 * 1024 * 1024
#: The most a PNG's width or height may be, as its format bounds them.
_PNG_MAX_SIDE: Final = 2**31 - 1
#: The bit depths each PNG color type allows, and its samples to a pixel.
_PNG_COLOR: Final = {
    0: ((1, 2, 4, 8, 16), 1),
    2: ((8, 16), 3),
    3: ((1, 2, 4, 8), 1),
    4: ((8, 16), 2),
    6: ((8, 16), 4),
}
#: Adam7's seven passes: each one's first column and row, then its step across and down.
_ADAM7: Final = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
#: The highest filter a PNG scanline may begin with: Paeth's.
_PNG_MAX_FILTER: Final = 4
#: How much pixel data is inflated at a time, so a file that inflates past its bound never takes more memory than this.
_INFLATE_STEP: Final = 1024 * 1024
#: JPEG's markers that start a frame: every SOF but the ones numbered as DHT, JPG, and DAC.
_JPEG_SOF: Final = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})
#: JPEG's markers that stand alone, without a length: TEM and the restart markers.
_JPEG_ALONE: Final = frozenset({0x01, *range(0xD0, 0xD8)})
_JPEG_SOI: Final = 0xD8
_JPEG_EOI: Final = 0xD9
_JPEG_SOS: Final = 0xDA
#: GIF's blocks, and the bit of a packed field that says a color table follows.
_GIF_EXTENSION: Final = 0x21
_GIF_IMAGE: Final = 0x2C
_GIF_TRAILER: Final = 0x3B
_GIF_TABLE: Final = 0x80
#: The smallest and largest code size GIF's LZW starts with.
_GIF_MIN_CODE: Final = 2
_GIF_MAX_CODE: Final = 8
#: How a VP8 key frame's header goes on, after its frame tag.
_VP8_START: Final = b"\x9d\x01\x2a"
#: How a VP8L bitstream begins.
_VP8L_SIGNATURE: Final = 0x2F
#: The flag in a VP8X header that says the image is animated.
_VP8X_ANIMATED: Final = 0x02


class ImageError(ValueError):
    """An image file is not whole, and why."""


def png(data: bytes) -> None:
    """Hold `data` to PNG's structure: its chunks, their checksums, and its pixel data.

    Raises:
        ImageError: It is not a PNG, or one cut short, with a broken checksum, or whose pixel data does not inflate to
            what its header says.
    """
    if not data.startswith(PNG_SIGNATURE):
        raise ImageError("it does not begin as a PNG does")
    chunks = list(_png_chunks(data))
    names = [name for name, _ in chunks]
    if not names or names[0] != b"IHDR":
        raise ImageError("its first chunk is not IHDR")
    if names[-1] != b"IEND":
        raise ImageError("it is cut short: it has no IEND chunk")
    width, height, depth, color, interlaced = _png_header(chunks[0][1])
    if b"IDAT" not in names:
        raise ImageError("it has no IDAT chunk, which holds its pixels")
    first = names.index(b"IDAT")
    last = len(names) - 1 - names[::-1].index(b"IDAT")
    if names[first : last + 1].count(b"IDAT") != last + 1 - first:
        raise ImageError("its IDAT chunks are not one after another")
    if color == 3 and b"PLTE" not in names[:first]:  # noqa: PLR2004 - PNG's palette color type.
        raise ImageError("it is drawn from a palette, but has no PLTE chunk before its pixels")
    samples = _PNG_COLOR[color][1]
    rows = _png_rows(width, height, depth * samples, interlaced=interlaced)
    _png_inflate((body for name, body in chunks[first : last + 1]), rows)


def jpeg(data: bytes) -> None:
    """Hold `data` to JPEG's structure: its segments, a frame, and a scan, before its end.

    Raises:
        ImageError: It is not a JPEG, or one cut short, or with a segment that does not fit or a frame or scan that is
            missing or does not add up.
    """
    if data[:2] != bytes((0xFF, _JPEG_SOI)):
        raise ImageError("it does not begin as a JPEG does")
    framed = scanned = False
    at = 2
    while (read := _jpeg_marker(data, at))[0] != _JPEG_EOI:
        marker, at = read
        if marker == _JPEG_SOI:
            raise ImageError("it begins a second image before its first ends")
        if marker in _JPEG_ALONE:
            continue
        segment, at = _jpeg_segment(data, marker, at)
        if marker in _JPEG_SOF:
            _jpeg_frame(segment)
            framed = True
        elif marker == _JPEG_SOS:
            if not framed:
                raise ImageError("it has a scan before its frame")
            _jpeg_scan(segment)
            scanned = True
            at = _jpeg_entropy(data, at)
    if not scanned:
        raise ImageError("it has no scan, which holds its pixels")


def gif(data: bytes) -> None:
    """Hold `data` to GIF's structure: its screen, its blocks, an image, and its trailer.

    Raises:
        ImageError: It is not a GIF, or one cut short, with a block it does not know, or without an image.
    """
    if data[:6] not in {b"GIF87a", b"GIF89a"}:
        raise ImageError("it does not begin as a GIF does")
    if len(data) < 13:  # noqa: PLR2004 - its header and logical screen descriptor.
        raise ImageError("it is cut short in its header")
    width, height, packed = struct.unpack_from("<HHB", data, 6)
    if not width or not height:
        raise ImageError("its screen has no width or no height")
    at = 13 + _gif_table(packed)
    images = 0
    while True:
        if at >= len(data):
            raise ImageError("it is cut short: it has no trailer")
        block = data[at]
        at += 1
        if block == _GIF_TRAILER:
            break
        if block == _GIF_EXTENSION:
            at = _gif_sub_blocks(data, at + 1)
        elif block == _GIF_IMAGE:
            at = _gif_image(data, at)
            images += 1
        else:
            raise ImageError(f"it has a block it does not know, 0x{block:02X}")
    if not images:
        raise ImageError("it has no image")


def webp(data: bytes) -> None:
    """Hold `data` to WebP's structure: its RIFF container, its chunks, and the image they hold.

    Raises:
        ImageError: It is not a WebP, or one cut short, or whose chunks do not hold an image a decoder knows.
    """
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":  # noqa: PLR2004 - RIFF's header.
        raise ImageError("it does not begin as a WebP does")
    (size,) = struct.unpack_from("<I", data, 4)
    if size + 8 > len(data):
        raise ImageError("it is cut short: its RIFF header says it is longer")
    chunks = list(_riff_chunks(data[12 : 8 + size]))
    if not chunks:
        raise ImageError("it holds no chunk")
    name, body = chunks[0]
    if name == b"VP8X":
        _webp_extended(body, chunks[1:])
    else:
        _webp_image(name, body)


def _png_chunks(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    """Walk a PNG's chunks, each held to its checksum, up to and including IEND.

    Yields:
        Each chunk's name and body.

    Raises:
        ImageError: A chunk does not fit in the file, or its checksum is wrong.
    """
    at = len(PNG_SIGNATURE)
    while at < len(data):
        if at + 12 > len(data):
            raise ImageError("it is cut short in a chunk")
        length, name = struct.unpack_from(">I4s", data, at)
        if length > _PNG_MAX_SIDE or at + 12 + length > len(data):
            raise ImageError(f"its {_name(name)} chunk does not fit in the file")
        body = data[at + 8 : at + 8 + length]
        (crc,) = struct.unpack_from(">I", data, at + 8 + length)
        if zlib.crc32(name + body) != crc:
            raise ImageError(f"its {_name(name)} chunk's checksum is wrong")
        yield name, body
        at += 12 + length
        if name == b"IEND":
            return


def _png_header(body: bytes) -> tuple[int, int, int, int, bool]:
    """Read a PNG's IHDR.

    Returns:
        Its width and height, bit depth, color type, and whether it is interlaced.

    Raises:
        ImageError: It is not 13 bytes, or what it says is not a PNG's.
    """
    if len(body) != 13:  # noqa: PLR2004 - IHDR's length.
        raise ImageError("its IHDR chunk is not 13 bytes")
    width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", body)
    if not 0 < width <= _PNG_MAX_SIDE or not 0 < height <= _PNG_MAX_SIDE:
        raise ImageError(f"its size, {width} by {height}, is not one a PNG may have")
    if color not in _PNG_COLOR or depth not in _PNG_COLOR[color][0]:
        raise ImageError(f"its color type {color} and bit depth {depth} are not a pair PNG knows")
    if compression or filtering or interlace not in {0, 1}:
        raise ImageError("its IHDR names a compression, filter, or interlace PNG does not know")
    return width, height, depth, color, interlace == 1


def _png_rows(width: int, height: int, bits: int, *, interlaced: bool) -> list[tuple[int, int, int]]:
    """Lay out a PNG's inflated pixel data: one run of scanlines, or one to each of Adam7's passes.

    Returns:
        Each run's first byte, its scanlines' length with their filter byte, and their count.

    Raises:
        ImageError: The pixel data would inflate past MAX_PIXEL_BYTES.
    """
    passes = _ADAM7 if interlaced else ((0, 0, 1, 1),)
    rows: list[tuple[int, int, int]] = []
    at = 0
    for x, y, dx, dy in passes:
        across, down = -(-(width - x) // dx) if width > x else 0, -(-(height - y) // dy) if height > y else 0
        if across and down:
            line = 1 + -(-across * bits // 8)
            rows.append((at, line, down))
            at += line * down
            if at > MAX_PIXEL_BYTES:
                msg = f"its pixels, {width} by {height}, would take more than {MAX_PIXEL_BYTES:,} bytes to draw"
                raise ImageError(msg)
    return rows


def _png_inflate(bodies: Iterator[bytes], rows: Sequence[tuple[int, int, int]]) -> None:
    """Inflate a PNG's IDAT chunks a step at a time, keeping none of it, and hold it to the scanlines it must make.

    Raises:
        ImageError: It is not zlib's, it ends early or runs long, or a scanline begins with a filter PNG does not know.
    """
    want = rows[-1][0] + rows[-1][1] * rows[-1][2]
    inflate = zlib.decompressobj()
    made = 0
    try:
        for body in bodies:
            pending = body
            while pending and not inflate.eof:
                out = inflate.decompress(pending, _INFLATE_STEP)
                pending = inflate.unconsumed_tail
                if made + len(out) > want:
                    raise ImageError("its pixel data runs past the size its header says")
                if not _png_filters(out, made, rows):
                    raise ImageError("a scanline of its pixel data begins with a filter PNG does not know")
                made += len(out)
    except zlib.error as e:
        raise ImageError(f"its pixel data is not zlib's: {e}") from e
    if not inflate.eof or made != want:
        raise ImageError("its pixel data is cut short")


def _png_filters(out: bytes, offset: int, rows: Sequence[tuple[int, int, int]]) -> bool:
    """Tell whether every scanline that begins in `out`, pixel data from `offset` on, begins with a filter PNG knows.

    Returns:
        Whether it does.
    """
    end = offset + len(out)
    for start, line, count in rows:
        low, high = max(start, offset), min(start + line * count, end)
        if low < high:
            first = low + (start - low) % line
            if max(out[first - offset : high - offset : line], default=0) > _PNG_MAX_FILTER:
                return False
    return True


def _jpeg_marker(data: bytes, at: int) -> tuple[int, int]:
    """Read the JPEG marker at `at`, past any fill bytes before it.

    Returns:
        The marker's code, and where its segment begins.

    Raises:
        ImageError: The file ends first, or what is there is not a marker.
    """
    if at >= len(data) or data[at] != 0xFF:  # noqa: PLR2004 - every marker begins with 0xFF.
        raise ImageError("it is cut short, or has bytes between its segments that are not a marker")
    while at < len(data) and data[at] == 0xFF:  # noqa: PLR2004 - fill bytes.
        at += 1
    if at >= len(data):
        raise ImageError("it is cut short in a marker")
    return data[at], at + 1


def _jpeg_segment(data: bytes, marker: int, at: int) -> tuple[bytes, int]:
    """Read the JPEG segment whose length begins at `at`.

    Returns:
        Its body, after its length, and where the next marker begins.

    Raises:
        ImageError: It does not fit in the file.
    """
    if at + 2 > len(data):
        raise ImageError("it is cut short in a segment's length")
    (length,) = struct.unpack_from(">H", data, at)
    if length < 2 or at + length > len(data):  # noqa: PLR2004 - a length counts its own two bytes.
        raise ImageError(f"its segment 0xFF{marker:02X} does not fit in the file")
    return data[at + 2 : at + length], at + length


def _jpeg_frame(segment: bytes) -> None:
    """Hold a JPEG's frame header to what it must say.

    Raises:
        ImageError: Its size, its components, or its length do not add up.
    """
    if len(segment) < 6:  # noqa: PLR2004 - precision, height, width, and the components' count.
        raise ImageError("its frame header is cut short")
    _, height, width, components = struct.unpack_from(">BHHB", segment)
    if not width or not height:
        raise ImageError("its frame has no width or no height")
    if not 1 <= components <= 4 or len(segment) != 6 + 3 * components:  # noqa: PLR2004 - JPEG's bounds.
        raise ImageError("its frame's components do not add up")


def _jpeg_scan(segment: bytes) -> None:
    """Hold a JPEG's scan header to what it must say.

    Raises:
        ImageError: Its components, or its length, do not add up.
    """
    components = segment[0] if segment else 0
    if not 1 <= components <= 4 or len(segment) != 4 + 2 * components:  # noqa: PLR2004 - JPEG's bounds.
        raise ImageError("its scan's components do not add up")


def _jpeg_entropy(data: bytes, at: int) -> int:
    """Pass over a JPEG scan's coded data, which runs to the next marker but a restart.

    Returns:
        Where that marker begins.

    Raises:
        ImageError: The file ends first.
    """
    while True:
        at = data.find(b"\xff", at)
        if at == -1 or at + 1 >= len(data):
            raise ImageError("it is cut short in its pixel data")
        follows = data[at + 1]
        # 0xFF 0x00 is a coded 0xFF, a restart marker is part of the scan, and 0xFF 0xFF is fill before a marker.
        if follows == 0 or 0xD0 <= follows <= 0xD7:  # noqa: PLR2004 - JPEG's restart markers.
            at += 2
        elif follows == 0xFF:  # noqa: PLR2004 - a fill byte.
            at += 1
        else:
            return at


def _gif_table(packed: int) -> int:
    """Say how long the color table a GIF's packed field announces is.

    Returns:
        Its bytes, or 0 when there is none.
    """
    return 3 * 2 ** ((packed & 0x07) + 1) if packed & _GIF_TABLE else 0


def _gif_image(data: bytes, at: int) -> int:
    """Pass over a GIF's image, from just past its separator.

    Returns:
        Where the block after it begins.

    Raises:
        ImageError: It is cut short, has no size, or its pixel data is not LZW's as GIF writes it.
    """
    if at + 10 > len(data):
        raise ImageError("it is cut short in an image")
    _, _, width, height, packed = struct.unpack_from("<HHHHB", data, at)
    if not width or not height:
        raise ImageError("an image in it has no width or no height")
    at += 9 + _gif_table(packed)
    if at >= len(data):
        raise ImageError("it is cut short in an image")
    if not _GIF_MIN_CODE <= data[at] <= _GIF_MAX_CODE:
        raise ImageError("an image's pixel data does not start as GIF's does")
    end = _gif_sub_blocks(data, at + 1)
    if end == at + 2:
        raise ImageError("an image in it has no pixel data")
    return end


def _gif_sub_blocks(data: bytes, at: int) -> int:
    """Pass over a GIF's run of sub-blocks, each its length and then its bytes, to the empty one that ends them.

    Returns:
        Where the block after them begins.

    Raises:
        ImageError: The file ends first.
    """
    while True:
        if at >= len(data):
            raise ImageError("it is cut short in a block")
        size = data[at]
        at += 1 + size
        if not size:
            return at
        if at > len(data):
            raise ImageError("it is cut short in a block")


def _riff_chunks(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    """Walk a RIFF container's chunks, each padded to an even length.

    Yields:
        Each chunk's name and body.

    Raises:
        ImageError: A chunk does not fit.
    """
    at = 0
    while at < len(data):
        if at + 8 > len(data):
            raise ImageError("it is cut short in a chunk")
        name, size = struct.unpack_from("<4sI", data, at)
        if at + 8 + size > len(data):
            raise ImageError(f"its {_name(name)} chunk does not fit in the file")
        yield name, data[at + 8 : at + 8 + size]
        at += 8 + size + size % 2


def _webp_extended(header: bytes, chunks: Sequence[tuple[bytes, bytes]]) -> None:
    """Hold an extended WebP, past its VP8X header, to holding an image or an animation.

    Raises:
        ImageError: Its header is cut short, or it holds no image, or an animation frame of it is not whole.
    """
    if len(header) != 10:  # noqa: PLR2004 - VP8X's length.
        raise ImageError("its VP8X chunk is not 10 bytes")
    names = [name for name, _ in chunks]
    if not header[0] & _VP8X_ANIMATED:
        images = [(name, body) for name, body in chunks if name in {b"VP8 ", b"VP8L"}]
        if not images:
            raise ImageError("it holds no image: no VP8 or VP8L chunk")
        _webp_image(*images[0])
        return
    frames = [body for name, body in chunks if name == b"ANMF"]
    if b"ANIM" not in names or not frames:
        raise ImageError("it says it is animated, but holds no ANIM chunk or no frame")
    for frame in frames:
        if len(frame) < 16:  # noqa: PLR2004 - a frame's header.
            raise ImageError("an animation frame in it is cut short")
        inside = [(name, body) for name, body in _riff_chunks(frame[16:]) if name in {b"VP8 ", b"VP8L"}]
        if not inside:
            raise ImageError("an animation frame in it holds no image")
        _webp_image(*inside[0])


def _webp_image(name: bytes, body: bytes) -> None:
    """Hold a WebP's image chunk, VP8 or VP8L, to how its bitstream begins.

    Raises:
        ImageError: It is neither, or its header is cut short or does not say a size.
    """
    match name:
        case b"VP8 ":
            if len(body) < 10 or body[0] & 1 or body[3:6] != _VP8_START:  # noqa: PLR2004 - a key frame's header.
                raise ImageError("its VP8 chunk does not begin as a key frame does")
            width, height = struct.unpack_from("<HH", body, 6)
            if not width & 0x3FFF or not height & 0x3FFF:
                raise ImageError("its VP8 image has no width or no height")
        case b"VP8L":
            if len(body) < 5 or body[0] != _VP8L_SIGNATURE:  # noqa: PLR2004 - VP8L's header.
                raise ImageError("its VP8L chunk does not begin as VP8L does")
            if int.from_bytes(body[1:5], "little") >> 29:
                raise ImageError("its VP8L chunk names a version that does not exist")
        case _:
            raise ImageError(f"its first chunk, {_name(name)}, is not one a WebP begins with")


def _name(name: bytes) -> str:
    return name.decode("latin-1").strip()

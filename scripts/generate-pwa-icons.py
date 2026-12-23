"""Generate the Everyday app icons using only the Python standard library."""
from pathlib import Path
import struct
import zlib

ASSETS = Path(__file__).resolve().parents[1] / "chat"


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def icon(size):
    background = bytes((70, 91, 60))
    foreground = bytes((250, 250, 244))
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            u, v = x / size, y / size
            letter = (0.32 <= u <= 0.41 and 0.27 <= v <= 0.73) or (
                0.32 <= u <= 0.68 and (0.27 <= v <= 0.35 or 0.46 <= v <= 0.54 or 0.65 <= v <= 0.73)
            )
            rows.extend(foreground if letter else background)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    for size in (192, 512):
        (ASSETS / f"everyday-{size}.png").write_bytes(icon(size))

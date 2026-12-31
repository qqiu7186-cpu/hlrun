from __future__ import annotations

import struct
import zlib

Color = tuple[int, int, int]


class Canvas:
    """Tiny dependency-free RGB canvas for PNG frames."""

    def __init__(self, width: int, height: int, background: Color = (14, 18, 28)):
        self.width = width
        self.height = height
        self.pixels = bytearray(background * (width * height))

    def rect(self, x: float, y: float, w: float, h: float, color: Color) -> None:
        x0 = max(0, int(round(x)))
        y0 = max(0, int(round(y)))
        x1 = min(self.width, int(round(x + w)))
        y1 = min(self.height, int(round(y + h)))
        row = bytes(color) * max(0, x1 - x0)
        for py in range(y0, y1):
            start = (py * self.width + x0) * 3
            self.pixels[start : start + len(row)] = row

    def circle(self, cx: float, cy: float, r: float, color: Color) -> None:
        rr = r * r
        for py in range(max(0, int(cy - r)), min(self.height, int(cy + r) + 1)):
            for px in range(max(0, int(cx - r)), min(self.width, int(cx + r) + 1)):
                if (px + 0.5 - cx) ** 2 + (py + 0.5 - cy) ** 2 <= rr:
                    idx = (py * self.width + px) * 3
                    self.pixels[idx : idx + 3] = bytes(color)

    def to_png(self) -> bytes:
        raw = bytearray()
        stride = self.width * 3
        for y in range(self.height):
            raw.append(0)
            raw.extend(self.pixels[y * stride : (y + 1) * stride])

        def chunk(tag: bytes, data: bytes) -> bytes:
            return (
                struct.pack(">I", len(data))
                + tag
                + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            )

        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
            + chunk(b"IEND", b"")
        )

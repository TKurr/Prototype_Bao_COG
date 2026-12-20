"""Read authenticated TIFF metadata and locate tiles for an image window."""

import io

import tifffile

from .ranges import Span


def tile_spans(source, level, window, file_size):
    x, y, width, height = window
    with tifffile.TiffFile(source) as image:
        levels = image.series[0].levels
        if not 0 <= level < len(levels):
            raise ValueError(f"Level must be between 0 and {len(levels) - 1}")
        page = levels[level].pages[0]
        if not page.is_tiled or page.imagedepth != 1 or (
            page.planarconfig == 2 and page.samplesperpixel > 1
        ):
            raise ValueError("Expected a tiled 2D TIFF with contiguous samples")
        if (
            min(x, y) < 0 or min(width, height) <= 0
            or x + width > page.imagewidth or y + height > page.imagelength
        ):
            raise ValueError(f"Window must fit inside {page.imagewidth} × {page.imagelength}")
        tile_width, tile_height = page.tilewidth, page.tilelength
        columns = (page.imagewidth + tile_width - 1) // tile_width
        spans = []
        for row in range(y // tile_height, (y + height - 1) // tile_height + 1):
            for col in range(x // tile_width, (x + width - 1) // tile_width + 1):
                index = row * columns + col
                start, size = page.dataoffsets[index], page.databytecounts[index]
                if start == 0 and size == 0:  # Sparse tile described by verified metadata.
                    continue
                if start <= 0 or size <= 0 or start + size > file_size:
                    raise ValueError(f"Invalid tile range for tile {index}")
                spans.append(Span(start, start + size))
    return sorted(set(spans))


class VerifiedMetadataReader(io.RawIOBase):
    """Seekable TIFF input that returns bytes only from cached, verified pages."""

    def __init__(self, client, block_size):
        super().__init__()
        self.client = client
        self.block_size = block_size
        self.position = 0
        self.pages = {}

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        origins = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.client.size}
        position = origins[whence] + offset
        if position < 0:
            raise ValueError("Cannot seek before the start of the raster")
        self.position = position
        return position

    def readinto(self, buffer):
        buffer = memoryview(buffer).cast("B")
        count = min(len(buffer), max(0, self.client.size - self.position))
        copied = 0
        while copied < count:
            start = self.position // self.block_size * self.block_size
            if start not in self.pages:
                end = min(start + self.block_size, self.client.size)
                self.pages[start] = self.client.fetch_span(Span(start, end))
            page = self.pages[start]
            offset = self.position - start
            length = min(count - copied, len(page) - offset)
            buffer[copied:copied + length] = page[offset:offset + length]
            self.position += length
            copied += length
        return copied

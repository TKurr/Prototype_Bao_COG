"""Byte ranges and the coalescing policy used in the benchmark."""

from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Span:
    start: int
    end: int  # Exclusive

    @property
    def size(self):
        return self.end - self.start


def coalesce(spans, max_gap):
    merged = []
    for span in sorted(spans):
        if merged and span.start - merged[-1].end <= max_gap:
            merged[-1] = Span(merged[-1].start, max(merged[-1].end, span.end))
        else:
            merged.append(span)
    return merged

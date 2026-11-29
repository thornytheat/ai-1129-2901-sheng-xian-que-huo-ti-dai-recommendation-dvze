from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Span:
    text: str
    start: int
    end: int

    def report(self, original):
        return {
            "id": f"{self.start}:{self.end}",
            "title": original[self.start:self.end],
            "detail": f"规范词 {self.text}",
            "value": self.end - self.start,
        }


@dataclass(frozen=True)
class Pack:
    weight_g: Decimal
    units: int

    @property
    def unit_g(self):
        return self.weight_g / self.units


@dataclass(frozen=True)
class Intent:
    product: str
    words: tuple[str, ...]
    pack: Pack
    excluded: frozenset[str]
    allow_brand_change: bool

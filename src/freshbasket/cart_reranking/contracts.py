from dataclasses import dataclass
from datetime import datetime
from math import isfinite


@dataclass(frozen=True)
class Impression:
    sku: str
    time: datetime
    propensity: float
    accepted: bool
    event_key: str

    @classmethod
    def read(cls, item):
        seen=datetime.fromisoformat(item['shown_at'])
        p=float(item['propensity'])
        if seen.tzinfo is None or not isfinite(p) or not 0 < p <= 1:
            raise ValueError('INVALID_EXPOSURE')
        if type(item['accepted']) is not bool:
            raise ValueError('INVALID_EXPOSURE_OUTCOME')
        return cls(item['sku'],seen,p,item['accepted'],item['event_id'])


@dataclass(frozen=True)
class Rating:
    sku: str
    score: float
    acceptance: float
    examples: int
    brand: str
    costs: int
    units: int

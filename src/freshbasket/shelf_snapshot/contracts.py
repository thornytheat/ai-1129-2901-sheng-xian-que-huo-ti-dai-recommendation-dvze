from dataclasses import dataclass
from datetime import datetime


def timestamp(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError('INVENTORY_TIMEZONE_REQUIRED')
    return result


@dataclass(frozen=True)
class Event:
    sku: str
    branch: str
    effective: datetime
    recorded: datetime
    version: int
    on_shelf: int
    pending: int
    hold: int
    expires: datetime

    @classmethod
    def read(cls, item):
        counts = tuple(item[key] for key in ('on_shelf','pending','hold'))
        if any(type(number) is not int or number < 0 for number in counts):
            raise ValueError('INVALID_INVENTORY_COUNTS')
        return cls(item['sku'], item['branch'], timestamp(item['effective']), timestamp(item['recorded']),
                   item['version'], *counts, timestamp(item['expires']))

    @property
    def sellable(self):
        return max(0, self.on_shelf - self.pending - self.hold)

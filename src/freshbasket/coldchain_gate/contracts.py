from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class BasketLimits:
    units_needed: Decimal
    cost_cap: Decimal
    temperature: frozenset[str]
    allergens: frozenset[str]
    same_brand: bool
    min_shelf_hours: int
    max_overfill: Decimal

    @classmethod
    def read(cls, scenario, intent):
        return cls(Decimal(str(intent['grams'])),Decimal(str(scenario['cost_cap'])),
                   frozenset(scenario['delivery_chains']),frozenset(intent['excluded']),
                   not intent['allow_brand_change'],scenario['min_hours'],
                   Decimal(str(scenario.get('max_overfill',.3))))


@dataclass(frozen=True)
class Judgment:
    sku: str
    reasons: tuple[str,...]
    units: int
    money: Decimal
    surplus_g: Decimal

    def as_record(self):
        return {'id':self.sku,'reasons':list(self.reasons),'units':self.units,
                'cost_cents':int(self.money * 100),'extra_g':float(self.surplus_g)}

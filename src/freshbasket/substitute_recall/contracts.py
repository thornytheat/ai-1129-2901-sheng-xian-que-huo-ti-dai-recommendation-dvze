from dataclasses import dataclass


@dataclass(frozen=True)
class Product:
    key: str
    name: str
    words: tuple[str,...]
    use_cases: frozenset[str]
    chain: str
    brand: str
    grams: int

    @classmethod
    def read(cls, raw):
        grams = raw['grams']
        if type(grams) is not int or grams <= 0:
            raise ValueError('NONPOSITIVE_CATALOG_WEIGHT')
        return cls(raw['sku'],raw['name'],tuple(raw['search_tokens']),frozenset(raw['use_cases']),
                   raw['chain'],raw['brand'],grams)


@dataclass(frozen=True)
class Hit:
    sku: str
    ranks: tuple[int | None,...]
    fused: float

    def evidence(self):
        return {'id':self.sku,'ranks':list(self.ranks),'score':self.fused}

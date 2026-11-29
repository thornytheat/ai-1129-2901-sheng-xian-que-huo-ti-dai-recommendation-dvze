from dataclasses import dataclass


@dataclass(frozen=True)
class Relevance:
    sku: str
    grade: int

    @classmethod
    def read(cls, item):
        value=item['grade']
        if type(value) is not int or not 0 <= value <= 3:
            raise ValueError('INVALID_JUDGMENT_GRADE')
        return cls(item['sku'],value)


@dataclass(frozen=True)
class Funnel:
    recalled: frozenset[str]
    passed: frozenset[str]
    rejected: frozenset[str]
    selected: frozenset[str]
    omitted: frozenset[str]

    def assert_conserved(self):
        if self.passed & self.rejected or self.passed | self.rejected != self.recalled:
            raise ValueError('GATE_ACCOUNTING_MISMATCH')
        if self.selected & self.omitted or self.selected | self.omitted != self.passed:
            raise ValueError('RANK_ACCOUNTING_MISMATCH')

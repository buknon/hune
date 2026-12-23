"""Free, offline baseline: the regular expressions of the domain pack."""

from hune.core.contracts import Segment
from hune.core.ports import DomainPack, Draft


class RulesExtractor:
    version = "rules"
    costly = False  # recomputed at each run: nothing to keep, and a new rule applies at once

    def extract(self, segment: Segment, pack: DomainPack) -> list[Draft]:
        return pack.extract_with_rules(segment)

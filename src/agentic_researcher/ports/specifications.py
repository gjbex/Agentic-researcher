"""Historical specification ownership without a storage backend dependency."""

from typing import Protocol

from agentic_researcher.domain.references import SpecificationRef
from agentic_researcher.domain.specification_snapshots import SpecificationSnapshot
from agentic_researcher.ports.errors import OperationContext
from agentic_researcher.ports.repositories import SpecificationRepository


class SpecificationSnapshotRepository(SpecificationRepository, Protocol):
    def create(
        self, snapshot: SpecificationSnapshot, *, context: OperationContext
    ) -> SpecificationRef: ...

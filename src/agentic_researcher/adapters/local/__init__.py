"""Local process execution adapter."""

from agentic_researcher.adapters.local.comparison import LocalEvidenceQueries
from agentic_researcher.adapters.local.executor import (
    LocalProcessExecutor,
    NeverCancelled,
    ProcessHandle,
    ProcessLauncher,
    SubprocessLauncher,
)
from agentic_researcher.adapters.local.planning import (
    LocalPlanningIdentityResolver,
    inspect_local_executable,
)

__all__ = [
    "LocalProcessExecutor",
    "LocalEvidenceQueries",
    "LocalPlanningIdentityResolver",
    "NeverCancelled",
    "ProcessHandle",
    "ProcessLauncher",
    "SubprocessLauncher",
    "inspect_local_executable",
]

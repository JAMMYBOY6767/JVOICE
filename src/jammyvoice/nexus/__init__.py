"""NEXUS integration: JARVIS hands objectives to NEXUS, follows them, and says when they are done.

The design is docs/nexus-integration.md and the contract docs/nexus-contract.md. Nothing here is imported
unless `nexus.enabled` is true, and nothing outside this package knows how NEXUS is reached.
"""


class NexusError(Exception):
    """Something went wrong, said plainly (it is spoken)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    message: str
    evidence: str
    source: str = "deterministic"


@dataclass
class AuditResult:
    call_id: str
    status: str
    findings: list[Finding] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def safe(self) -> bool:
        return self.status == "clear" and not self.findings and not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "status": self.status,
            "safe": self.safe,
            "findings": [asdict(item) for item in self.findings],
            "errors": list(self.errors),
        }

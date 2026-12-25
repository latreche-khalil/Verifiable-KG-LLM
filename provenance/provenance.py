"""
provenance/provenance.py
Minimal Reference Implementation of W3C PROV-O Evidence Certificates (JSON-LD)
with SHA-256 content fingerprints and HMAC-SHA256 tamper-detection signatures.

Scope note: Uses Python's standard library (hashlib/hmac) for educational
demonstration of integrity and signature checks; production deployments should
use asymmetric public-key cryptography (e.g., Ed25519 / W3C Verifiable Credentials).
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

DEMO_SIGNING_KEY = b"verifiable-kg-llm-demo-registrar-key-v1"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sign_payload(text: str, key: bytes = DEMO_SIGNING_KEY) -> str:
    """Compute a deterministic HMAC-SHA256 demo signature over source text."""
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_signature(text: str, provided_signature: str, key: bytes = DEMO_SIGNING_KEY) -> bool:
    """Constant-time verification of a demo HMAC-SHA256 signature."""
    expected = sign_payload(text, key=key)
    return hmac.compare_digest(expected, provided_signature)


@dataclass
class ProvenanceCertificate:
    claim_id: str
    subject: str
    predicate: str
    obj: str
    verdict: str  # SUPPORTED | REFUTED | UNKNOWN | SHACL_REJECTED | SIGNATURE_INVALID | STALE_REVERIFY
    shacl_conforms: bool
    source_entity: str
    source_excerpt_sha256: str
    source_signature: Optional[str]
    generated_by_activity: str
    attributed_agent: str
    generated_at: str
    reasoning_path: List[str]
    explanation: str

    def to_prov_jsonld(self) -> Dict[str, Any]:
        """Serialize as a portable W3C PROV-O JSON-LD evidence artifact."""
        return {
            "@context": {
                "prov": "http://www.w3.org/ns/prov#",
                "ex": "https://univ-skikda.dz/curriculum#",
            },
            "@id": f"ex:cert/{self.claim_id}",
            "@type": ["prov:Entity", "ex:EvidenceCertificate"],
            "ex:claimTriple": {
                "subject": self.subject,
                "predicate": self.predicate,
                "object": self.obj,
            },
            "ex:verdict": self.verdict,
            "ex:shaclConforms": self.shacl_conforms,
            "ex:reasoningPath": self.reasoning_path,
            "ex:explanation": self.explanation,
            "prov:wasDerivedFrom": {
                "@id": self.source_entity,
                "ex:sha256": self.source_excerpt_sha256,
                "ex:hmacSignature": self.source_signature,
            },
            "prov:wasGeneratedBy": self.generated_by_activity,
            "prov:wasAttributedTo": self.attributed_agent,
            "prov:generatedAtTime": self.generated_at,
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_prov_jsonld(), indent=indent)


def build_certificate(
    claim_id: str,
    subject: str,
    predicate: str,
    obj: str,
    verdict: str,
    shacl_conforms: bool,
    source_entity: str,
    source_text: str,
    reasoning_path: List[str],
    explanation: str,
    activity: str = "ex:VerifiableKGLLMPipeline_v1",
    agent: str = "ex:SymbolicVerificationGate",
) -> ProvenanceCertificate:
    return ProvenanceCertificate(
        claim_id=claim_id,
        subject=subject,
        predicate=predicate,
        obj=obj,
        verdict=verdict,
        shacl_conforms=shacl_conforms,
        source_entity=source_entity,
        source_excerpt_sha256=sha256_text(source_text),
        source_signature=sign_payload(source_text),
        generated_by_activity=activity,
        attributed_agent=agent,
        generated_at=datetime.now(timezone.utc).isoformat(),
        reasoning_path=reasoning_path,
        explanation=explanation,
    )

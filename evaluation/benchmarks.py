"""
evaluation/benchmarks.py
Curated 12-scenario unit verification suite for the Minimal Reference Implementation
of a Verifiable KG-LLM Pipeline.

Covers all six critical failure & epistemic categories:
  1. Contradictory Facts (functional code conflict + mandatory-vs-recommended clash)
  2. Missing Provenance (SHACL minCount gate rejection)
  3. Invalid Signatures (tampered HMAC-SHA256 source credential)
  4. Unknown Facts (Open-World Assumption calibrated abstention)
  5. Incorrect Entity Extraction (LLM entity typo & wrong-class Study->Course extraction)
  6. Stale Knowledge Graph Information (expired 2019 syllabus flagged for re-verification)
  + Positive deductive/traversal checks and the SHACL-valid-but-factually-false case.

IMPORTANT EVALUATION CAVEAT:
  Passing these 12 curated unit scenarios confirms only that the minimal prototype
  handles these explicitly modeled cases; it does NOT establish universal correctness
  across arbitrary inputs or full W3C OWL 2 / SHACL engine conformance.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reasoning.reasoner import CandidateClaim, CurriculumReasoner


def run_benchmark() -> None:
    reasoner = CurriculumReasoner()

    cases: List[Tuple[str, CandidateClaim, str, bool]] = [
        (
            "1. Transitive Deduction (DeepLearning -> subfieldOf -> AI)",
            CandidateClaim("T1", "DeepLearning", "subfieldOf", "ArtificialIntelligence", None, "ex:Syllabus2026", "ex:Pipe"),
            "SUPPORTED",
            True,
        ),
        (
            "2. Direct Mandatory Prerequisite (LinearAlgebra -> DeepLearning)",
            CandidateClaim("T2", "LinearAlgebra", "mandatoryPrerequisiteFor", "DeepLearning", "mandatory", "ex:Syllabus2026", "ex:Pipe"),
            "SUPPORTED",
            True,
        ),
        (
            "3. Direct Mandatory Edge (MachineLearning -> DeepLearning)",
            CandidateClaim("T3", "MachineLearning", "mandatoryPrerequisiteFor", "DeepLearning", "mandatory", "ex:Syllabus2026", "ex:Pipe"),
            "SUPPORTED",
            True,
        ),
        (
            "4. Recommended Tooling Distinction (Python -> DeepLearning)",
            CandidateClaim("T4", "Python", "recommendedPrerequisiteFor", "DeepLearning", "recommended", "ex:Syllabus2026", "ex:Pipe"),
            "SUPPORTED",
            True,
        ),
        (
            "5. Contradictory Fact — Functional Code Conflict (ML != CS999)",
            CandidateClaim("T5", "MachineLearning", "courseCode", "CS999", None, "ex:RegistrarCatalog2026", "ex:Pipe"),
            "REFUTED",
            True,
        ),
        (
            "6. Contradictory Fact — Mandatory vs. Recommended Clash (Python !mandatory DL)",
            CandidateClaim("T6", "Python", "mandatoryPrerequisiteFor", "DeepLearning", "mandatory", "ex:Syllabus2026", "ex:Pipe"),
            "REFUTED",
            True,
        ),
        (
            "7. Missing Provenance — SHACL Gate Rejection (No prov:wasDerivedFrom)",
            CandidateClaim("T7", "LinearAlgebra", "mandatoryPrerequisiteFor", "DeepLearning", "mandatory", None, None),
            "SHACL_REJECTED",
            False,
        ),
        (
            "8. Syntactic != Factual Truth — SHACL-Valid BUT False (Python -> mandatory -> Biology)",
            CandidateClaim("T8", "Python", "mandatoryPrerequisiteFor", "Biology", "mandatory", "ex:Syllabus2026", "ex:Pipe"),
            "REFUTED",
            True,  # SHACL conforms=True, Domain Verification catches falsehood!
        ),
        (
            "9. Unknown Fact — Open-World Abstention (Unindexed LinearAlgebra -> Biology)",
            CandidateClaim("T9", "LinearAlgebra", "recommendedPrerequisiteFor", "Biology", "recommended", "ex:Syllabus2026", "ex:Pipe"),
            "UNKNOWN",
            True,
        ),
        (
            "10. Invalid Signature — Tampered Cryptographic Credential Rejected",
            CandidateClaim(
                "T10", "LinearAlgebra", "mandatoryPrerequisiteFor", "DeepLearning",
                "mandatory", "ex:Syllabus2026", "ex:Pipe", signature="deadbeef0000tampered"
            ),
            "SIGNATURE_INVALID",
            True,  # SHACL conforms=True, Signature Integrity layer catches tampering!
        ),
        (
            "11. Incorrect Entity Extraction — Wrong Class / Typo (Study1 -> DeepLearnng)",
            CandidateClaim("T11", "Study1", "mandatoryPrerequisiteFor", "DeepLearnng", "mandatory", "ex:Syllabus2026", "ex:Pipe"),
            "SHACL_REJECTED",
            False,
        ),
        (
            "12. Stale Knowledge Graph Info — Superseded ex:Syllabus2019 (validUntil 2022)",
            CandidateClaim(
                "T12", "LinearAlgebra", "mandatoryPrerequisiteFor", "MachineLearning",
                "mandatory", "ex:Syllabus2019", "ex:Pipe", as_of_year=2026
            ),
            "STALE_REVERIFY",
            True,  # SHACL conforms=True, Temporal Freshness gate triggers re-verification!
        ),
    ]

    passed = 0
    print("=" * 84)
    print("Verifiable-KG-LLM Unit Suite (12 Curated Failure & Epistemic Scenarios)")
    print("=" * 84)
    for name, claim, exp_verdict, exp_shacl in cases:
        res = reasoner.verify_claim(claim)
        ok = (res.verdict == exp_verdict) and (res.shacl_conforms == exp_shacl)
        passed += int(ok)
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {name}")
        print(f"       Expected: verdict={exp_verdict}, shacl={exp_shacl} | "
              f"Got: verdict={res.verdict}, shacl={res.shacl_conforms}")

    print("-" * 84)
    print(f"Summary: {passed}/{len(cases)} curated unit scenarios passed.")
    print("Scope Note: Passing these 12 unit cases verifies only the modeled scenarios over")
    print("knowledge_graph/curriculum.ttl, ontology/ontology.owl, and validation/shapes.ttl")
    print("using RDFLib + pySHACL (RDFS inference + bounded transitive/functional checks);")
    print("it does not establish universal soundness or full OWL 2 DL tableau conformance")
    print("(e.g., HermiT/Pellet).")
    if passed != len(cases):
        sys.exit(1)


if __name__ == "__main__":
    run_benchmark()

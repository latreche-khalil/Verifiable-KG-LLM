"""
reasoning/reasoner.py
Minimal Reference Implementation of a Verifiable KG-LLM Pipeline (Python Standard Library).

IMPORTANT SCOPE & LIMITATIONS NOTICE:
  This module is an educational, zero-dependency reference prototype illustrating
  the architectural separation between:
    Syntactic Validity != Logical Validity != Factual Truth

  It implements a deliberate, explicitly bounded subset of checks over G_curriculum:
    1. Structural gate (subset of validation/shapes.ttl: class typing, requirementLevel
       enumeration, and mandatory PROV-O source/activity presence).
    2. Signature integrity check (demo HMAC-SHA256 verification when a signature is provided).
    3. Temporal freshness check (detecting stale/superseded KG provenance records).
    4. Minimal deductive subset (transitive closure over ex:subfieldOf, functional ex:courseCode
       conflict check, and explicit 1-2 hop mandatory vs. recommended prerequisite traversal).
    5. Domain verification & Open-World tri-state output (SUPPORTED / REFUTED / UNKNOWN).

  It is NOT a full W3C-conformant OWL 2 DL reasoner or SHACL processor. Production and
  standards-conformance workflows should validate ontology.owl, curriculum.ttl, and shapes.ttl
  with dedicated libraries (e.g., RDFLib, pySHACL, and an OWL 2 DL reasoner such as HermiT or Pellet).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from provenance.provenance import verify_signature


@dataclass(frozen=True)
class CandidateClaim:
    claim_id: str
    subject: str
    predicate: str
    obj: str
    requirement_level: Optional[str] = None
    source_entity: Optional[str] = None
    generated_by: Optional[str] = None
    signature: Optional[str] = None
    as_of_year: Optional[int] = None


@dataclass
class VerificationResult:
    verdict: str  # SUPPORTED | REFUTED | UNKNOWN | SHACL_REJECTED | SIGNATURE_INVALID | STALE_REVERIFY
    shacl_conforms: bool
    shacl_violations: List[str]
    reasoning_path: List[str]
    source_entity: str
    source_excerpt: str
    explanation: str


class CurriculumReasoner:
    """Minimal reference symbolic verifier & structural gate over G_curriculum."""

    def __init__(self) -> None:
        self.courses: Set[str] = {
            "Python",
            "LinearAlgebra",
            "MachineLearning",
            "DeepLearning",
            "Biology",
        }
        self.domains: Set[str] = {"ArtificialIntelligence"}
        self.studies: Dict[str, str] = {
            "Study1": "Empirical Evaluation of Feature Engineering in Machine Learning (2024)",
            "Study2": "Representational Scaling Laws in Deep Neural Architectures (2025)",
        }
        self.course_codes: Dict[str, str] = {
            "Python": "CS101",
            "LinearAlgebra": "MATH102",
            "MachineLearning": "CS301",
            "DeepLearning": "CS401",
            "Biology": "BIO101",
        }
        # OWL transitive property subset: ex:subfieldOf
        self.subfield_of: List[Tuple[str, str]] = [
            ("DeepLearning", "MachineLearning"),
            ("MachineLearning", "ArtificialIntelligence"),
        ]
        # Explicit prerequisite relations distinguishing mandatory vs. recommended
        self.mandatory_prereqs: List[Tuple[str, str]] = [
            ("LinearAlgebra", "MachineLearning"),
            ("MachineLearning", "DeepLearning"),
            ("LinearAlgebra", "DeepLearning"),
        ]
        self.recommended_prereqs: List[Tuple[str, str]] = [
            ("Python", "MachineLearning"),
            ("Python", "DeepLearning"),
        ]
        # Explicit negative domain constraints (closed curriculum exclusions)
        self.explicit_exclusions: Set[Tuple[str, str, str]] = {
            ("Python", "mandatoryPrerequisiteFor", "Biology"),
        }
        self.course_studies: Dict[str, List[str]] = {
            "MachineLearning": ["Study1"],
            "DeepLearning": ["Study2"],
        }
        # Authoritative source documents with temporal validity windows (valid_until year)
        self.source_docs: Dict[str, str] = {
            "ex:Syllabus2026": (
                "Official CS Curriculum Syllabus 2026 (Section 4.2, p. 11): "
                "DeepLearning (CS401) requires LinearAlgebra (MATH102) and MachineLearning (CS301) "
                "as mandatory prerequisites; Python (CS101) is recommended tooling."
            ),
            "ex:RegistrarCatalog2026": (
                "University Course Registry 2026: CS101=Python, MATH102=LinearAlgebra, "
                "CS301=MachineLearning, CS401=DeepLearning, BIO101=Biology (no CS mandatory prereqs)."
            ),
            "ex:Syllabus2019": (
                "Archived Legacy Syllabus 2019 (Superseded): MachineLearning prerequisites prior to 2023 revision."
            ),
        }
        self.source_valid_until: Dict[str, int] = {
            "ex:Syllabus2026": 2027,
            "ex:RegistrarCatalog2026": 2027,
            "ex:Syllabus2019": 2022,  # Superseded legacy syllabus for staleness testing
        }

    # ------------------------------------------------------------------
    # Stage A: Minimal Structural Gate (subset of validation/shapes.ttl)
    # ------------------------------------------------------------------
    def validate_shacl(self, claim: CandidateClaim) -> Tuple[bool, List[str]]:
        """
        Check structural typing & provenance constraints modeled after shapes.ttl.
        Crucially: syntactic/structural conformance != logical validity != factual truth.
        """
        violations: List[str] = []
        valid_entities = self.courses | self.domains | set(self.studies.keys())

        if claim.predicate in ("mandatoryPrerequisiteFor", "recommendedPrerequisiteFor", "prerequisiteFor"):
            if claim.subject not in self.courses:
                violations.append(
                    f"Structural sh:class violation: '{claim.subject}' is not a typed ex:Course "
                    "(possible entity extraction typo or wrong entity class)."
                )
            if claim.obj not in self.courses:
                violations.append(
                    f"Structural sh:class violation: '{claim.obj}' is not a typed ex:Course "
                    "(possible entity extraction typo or wrong entity class)."
                )
            if claim.requirement_level is not None and claim.requirement_level not in ("mandatory", "recommended"):
                violations.append(
                    f"Structural sh:in violation: requirementLevel '{claim.requirement_level}' "
                    "not in {mandatory, recommended}."
                )
        elif claim.predicate == "subfieldOf":
            if claim.subject not in (self.courses | self.domains):
                violations.append(f"Structural sh:class violation: '{claim.subject}' is not an ex:AcademicConcept.")
            if claim.obj not in (self.courses | self.domains):
                violations.append(f"Structural sh:class violation: '{claim.obj}' is not an ex:AcademicConcept.")
        elif claim.predicate == "courseCode":
            if claim.subject not in self.courses:
                violations.append(f"Structural sh:class violation: '{claim.subject}' is not a typed ex:Course.")
        else:
            if claim.subject not in valid_entities:
                violations.append(f"Structural entity violation: '{claim.subject}' not found in typed vocabulary.")

        # Mandatory W3C PROV-O metadata constraints
        if not claim.source_entity:
            violations.append("Structural minCount violation: missing prov:wasDerivedFrom source citation.")
        if not claim.generated_by:
            violations.append("Structural minCount violation: missing prov:wasGeneratedBy activity record.")

        return (len(violations) == 0), violations

    # ------------------------------------------------------------------
    # Stage B: Minimal Deductive Transitivity & 1-2 Hop Prerequisite Traversal
    # ------------------------------------------------------------------
    def deductive_superfields(self, concept: str) -> List[Tuple[str, List[str]]]:
        """Compute transitive closure over explicit ex:subfieldOf edges."""
        visited: Dict[str, List[str]] = {}
        queue: List[Tuple[str, List[str]]] = [(concept, [concept])]
        while queue:
            cur, path = queue.pop(0)
            for sub, sup in self.subfield_of:
                if sub == cur and sup not in visited:
                    new_path = path + [f"--subfieldOf--> {sup}"]
                    visited[sup] = new_path
                    queue.append((sup, new_path))
        return list(visited.items())

    def query_prerequisites(self, target_course: str, max_hops: int = 2) -> Dict[str, List[Dict[str, object]]]:
        """
        Execute 1- to max_hops traversal over explicit mandatory/recommended prerequisite edges.
        Does NOT blindly inherit prerequisites across subfieldOf without an explicit edge.
        """
        mandatory_hits: Dict[str, List[str]] = {}
        recommended_hits: Dict[str, List[str]] = {}

        frontier: List[Tuple[str, int, List[str]]] = [(target_course, 0, [target_course])]
        while frontier:
            cur, depth, rev_path = frontier.pop(0)
            if depth >= max_hops:
                continue
            for prereq, tgt in self.mandatory_prereqs:
                if tgt == cur:
                    path_str = [f"{prereq} --mandatoryPrerequisiteFor--> {cur}"] + (
                        rev_path[1:] if len(rev_path) > 1 else []
                    )
                    if prereq not in mandatory_hits:
                        mandatory_hits[prereq] = path_str
                    frontier.append((prereq, depth + 1, [prereq] + path_str))

        for prereq, tgt in self.recommended_prereqs:
            if tgt == target_course:
                recommended_hits[prereq] = [f"{prereq} --recommendedPrerequisiteFor--> {target_course}"]

        return {
            "mandatory": [
                {"course": c, "path": p, "studies": [self.studies[s] for s in self.course_studies.get(c, [])]}
                for c, p in mandatory_hits.items()
            ],
            "recommended": [
                {"course": c, "path": p, "studies": [self.studies[s] for s in self.course_studies.get(c, [])]}
                for c, p in recommended_hits.items()
            ],
            "target_studies": [
                {"id": s, "title": self.studies[s]} for s in self.course_studies.get(target_course, [])
            ],
        }

    # ------------------------------------------------------------------
    # Stage C: Integrity, Freshness, Domain Verification & Open-World Gate
    # ------------------------------------------------------------------
    def verify_claim(self, claim: CandidateClaim) -> VerificationResult:
        # 1. Structural gate (SHACL subset)
        shacl_ok, violations = self.validate_shacl(claim)
        if not shacl_ok:
            return VerificationResult(
                verdict="SHACL_REJECTED",
                shacl_conforms=False,
                shacl_violations=violations,
                reasoning_path=[],
                source_entity=claim.source_entity or "NONE",
                source_excerpt="",
                explanation="Blocked at structural SHACL gate before domain reasoning: " + "; ".join(violations),
            )

        src = claim.source_entity or "ex:Syllabus2026"
        excerpt = self.source_docs.get(src, "External unverified source claim.")

        # 2. Cryptographic signature check (if an external signature was attached)
        if claim.signature is not None:
            if not verify_signature(excerpt, claim.signature):
                return VerificationResult(
                    verdict="SIGNATURE_INVALID",
                    shacl_conforms=True,
                    shacl_violations=[],
                    reasoning_path=[f"SignatureCheck({src}) -> TAMPERED_OR_INVALID"],
                    source_entity=src,
                    source_excerpt=excerpt,
                    explanation=(
                        "Structural SHACL passed, but cryptographic signature verification FAILED: "
                        "source payload was tampered with or signed by an untrusted key."
                    ),
                )

        # 3. Temporal staleness check (preventing stale KG facts from being served as current)
        query_year = claim.as_of_year if claim.as_of_year is not None else 2026
        if src in self.source_valid_until and query_year > self.source_valid_until[src]:
            return VerificationResult(
                verdict="STALE_REVERIFY",
                shacl_conforms=True,
                shacl_violations=[],
                reasoning_path=[
                    f"TemporalCheck({src}: validUntil={self.source_valid_until[src]} < queryYear={query_year})"
                ],
                source_entity=src,
                source_excerpt=excerpt,
                explanation=(
                    f"Stale Knowledge Graph provenance detected: '{src}' expired in "
                    f"{self.source_valid_until[src]} (current query year: {query_year}). "
                    "Abstaining until re-verified against a current syllabus."
                ),
            )

        # 4. Explicit negative domain constraints (Syntactically valid != Factually true!)
        if (claim.subject, claim.predicate, claim.obj) in self.explicit_exclusions:
            return VerificationResult(
                verdict="REFUTED",
                shacl_conforms=True,
                shacl_violations=[],
                reasoning_path=[f"Exclusion({claim.subject}, {claim.predicate}, {claim.obj})"],
                source_entity="ex:RegistrarCatalog2026",
                source_excerpt=self.source_docs["ex:RegistrarCatalog2026"],
                explanation=(
                    "SHACL passed (both endpoints are valid Courses with provenance), "
                    "but Domain Verification REFUTED the claim against ex:RegistrarCatalog2026 "
                    "(Syntactic Validity != Logical Validity != Factual Truth)."
                ),
            )

        # 5. Functional datatype contradiction check: ex:courseCode
        if claim.predicate == "courseCode":
            if claim.subject in self.course_codes:
                actual = self.course_codes[claim.subject]
                if actual == claim.obj:
                    return VerificationResult(
                        verdict="SUPPORTED",
                        shacl_conforms=True,
                        shacl_violations=[],
                        reasoning_path=[f"{claim.subject} --courseCode--> {actual}"],
                        source_entity="ex:RegistrarCatalog2026",
                        source_excerpt=self.source_docs["ex:RegistrarCatalog2026"],
                        explanation=f"Verified exact functional courseCode {actual} for {claim.subject}.",
                    )
                return VerificationResult(
                    verdict="REFUTED",
                    shacl_conforms=True,
                    shacl_violations=[],
                    reasoning_path=[f"{claim.subject} --courseCode--> {actual} != {claim.obj}"],
                    source_entity="ex:RegistrarCatalog2026",
                    source_excerpt=self.source_docs["ex:RegistrarCatalog2026"],
                    explanation=f"Functional contradiction: {claim.subject} has code {actual}, not {claim.obj}.",
                )
            return VerificationResult(
                verdict="UNKNOWN",
                shacl_conforms=True,
                shacl_violations=[],
                reasoning_path=[],
                source_entity=src,
                source_excerpt="",
                explanation=f"Course '{claim.subject}' is not indexed; abstaining under Open-World Assumption.",
            )

        # 6. Transitive deduction subset: ex:subfieldOf
        if claim.predicate == "subfieldOf":
            for sup, path in self.deductive_superfields(claim.subject):
                if sup == claim.obj:
                    return VerificationResult(
                        verdict="SUPPORTED",
                        shacl_conforms=True,
                        shacl_violations=[],
                        reasoning_path=path,
                        source_entity="ex:Syllabus2026",
                        source_excerpt=self.source_docs["ex:Syllabus2026"],
                        explanation="Deductively entailed via transitive ex:subfieldOf chain.",
                    )
            return VerificationResult(
                verdict="UNKNOWN",
                shacl_conforms=True,
                shacl_violations=[],
                reasoning_path=[],
                source_entity=src,
                source_excerpt="",
                explanation="No subfieldOf derivation found; under OWA, absence of evidence != falsehood.",
            )

        # 7. Mandatory vs. Recommended prerequisites
        if claim.predicate == "mandatoryPrerequisiteFor":
            res = self.query_prerequisites(claim.obj, max_hops=2)
            for item in res["mandatory"]:
                if item["course"] == claim.subject:
                    return VerificationResult(
                        verdict="SUPPORTED",
                        shacl_conforms=True,
                        shacl_violations=[],
                        reasoning_path=item["path"],
                        source_entity="ex:Syllabus2026",
                        source_excerpt=self.source_docs["ex:Syllabus2026"],
                        explanation=f"Verified mandatory prerequisite path from {claim.subject} to {claim.obj}.",
                    )
            for item in res["recommended"]:
                if item["course"] == claim.subject:
                    return VerificationResult(
                        verdict="REFUTED",
                        shacl_conforms=True,
                        shacl_violations=[],
                        reasoning_path=item["path"],
                        source_entity="ex:Syllabus2026",
                        source_excerpt=self.source_docs["ex:Syllabus2026"],
                        explanation=(
                            f"Contradictory requirement level: {claim.subject} is recorded only as a "
                            f"recommended prerequisite for {claim.obj}, not mandatory."
                        ),
                    )
            return VerificationResult(
                verdict="UNKNOWN",
                shacl_conforms=True,
                shacl_violations=[],
                reasoning_path=[],
                source_entity=src,
                source_excerpt="",
                explanation="No mandatory prerequisite edge found; abstaining under Open-World Assumption.",
            )

        if claim.predicate == "recommendedPrerequisiteFor":
            if (claim.subject, claim.obj) in self.recommended_prereqs:
                return VerificationResult(
                    verdict="SUPPORTED",
                    shacl_conforms=True,
                    shacl_violations=[],
                    reasoning_path=[f"{claim.subject} --recommendedPrerequisiteFor--> {claim.obj}"],
                    source_entity="ex:Syllabus2026",
                    source_excerpt=self.source_docs["ex:Syllabus2026"],
                    explanation=f"Verified recommended prerequisite ({claim.subject} -> {claim.obj}).",
                )
            return VerificationResult(
                verdict="UNKNOWN",
                shacl_conforms=True,
                shacl_violations=[],
                reasoning_path=[],
                source_entity=src,
                source_excerpt="",
                explanation="Unobserved recommendation under Open-World Assumption.",
            )

        return VerificationResult(
            verdict="UNKNOWN",
            shacl_conforms=True,
            shacl_violations=[],
            reasoning_path=[],
            source_entity=src,
            source_excerpt="",
            explanation=f"Predicate '{claim.predicate}' is not governed by curated domain axioms (OWA abstention).",
        )

"""
reasoning/reasoner.py
Minimal Reference Implementation of a Verifiable KG-LLM Pipeline powered by
RDFLib and pySHACL (loading real RDF/Turtle, OWL 2, and W3C SHACL files).

IMPORTANT SCOPE & LIMITATIONS NOTICE:
  This module loads all domain facts, provenance records, temporal validity
  windows, and explicit exclusions directly from:
    - knowledge_graph/curriculum.ttl
    - ontology/ontology.owl
    - validation/shapes.ttl

  It executes real W3C SHACL validation via pySHACL (with RDFS inference)
  and illustrates the core separation between:
    Syntactic Validity != Logical Validity != Factual Truth

  Checks executed:
    1. Structural gate (real pySHACL validation against validation/shapes.ttl
       and ontology/ontology.owl using RDFS inference).
    2. Signature integrity check (demo HMAC-SHA256 verification when a
       signature is attached).
    3. Temporal freshness check (detecting stale/superseded KG provenance
       records using ex:validUntil loaded from curriculum.ttl).
    4. Bounded deductive reasoning (transitive closure over ex:subfieldOf,
       functional ex:courseCode conflict check, and explicit 1-2 hop mandatory
       vs. recommended prerequisite traversal over loaded RDF triples).
    5. Domain verification & Open-World tri-state output
       (SUPPORTED / REFUTED / UNKNOWN) using ex:ExplicitExclusion records
       loaded from curriculum.ttl.

  Scope boundary: This lightweight prototype uses RDFS inference inside pySHACL
  plus explicit Python graph traversal for transitive/functional checks; it is
  NOT a full OWL 2 DL tableau reasoner (such as HermiT or Pellet).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import pyshacl
from rdflib import Graph, Literal, Namespace, RDF, RDFS, SH, URIRef, XSD

from provenance.provenance import verify_signature

EX = Namespace("https://univ-skikda.dz/curriculum#")
PROV = Namespace("http://www.w3.org/ns/prov#")

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KG_PATH = REPO_ROOT / "knowledge_graph" / "curriculum.ttl"
DEFAULT_ONT_PATH = REPO_ROOT / "ontology" / "ontology.owl"
DEFAULT_SHAPES_PATH = REPO_ROOT / "validation" / "shapes.ttl"


def _local_name(node: object) -> str:
    """Extract the fragment/local name from an ex: URI or literal."""
    text = str(node)
    if "#" in text:
        return text.rsplit("#", 1)[1]
    if "/" in text:
        return text.rsplit("/", 1)[1]
    return text


def _resolve_ex_uri(value: str) -> URIRef:
    """Resolve an 'ex:Foo', full URI, or bare local name into an rdflib URIRef."""
    v = value.strip()
    if v.startswith("http://") or v.startswith("https://"):
        return URIRef(v)
    if v.startswith("ex:"):
        return EX[v[3:]]
    if v.startswith("prov:"):
        return PROV[v[5:]]
    safe = v.replace(" ", "_")
    return EX[safe]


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
    """RDF/OWL/SHACL-backed verifier over G_curriculum using RDFLib & pySHACL."""

    def __init__(
        self,
        kg_path: Optional[Path] = None,
        ontology_path: Optional[Path] = None,
        shapes_path: Optional[Path] = None,
    ) -> None:
        self.kg_path = Path(kg_path) if kg_path is not None else DEFAULT_KG_PATH
        self.ontology_path = Path(ontology_path) if ontology_path is not None else DEFAULT_ONT_PATH
        self.shapes_path = Path(shapes_path) if shapes_path is not None else DEFAULT_SHAPES_PATH

        # Load real RDF/Turtle, OWL 2, and SHACL graphs from disk
        self.kg = Graph()
        self.kg.parse(self.kg_path, format="turtle")

        self.ont_graph = Graph()
        self.ont_graph.parse(self.ontology_path, format="turtle")

        self.shacl_graph = Graph()
        self.shacl_graph.parse(self.shapes_path, format="turtle")

        # Populate structured lookup caches EXCLUSIVELY from the loaded RDF graph
        self.courses: Set[str] = set()
        self.domains: Set[str] = set()
        self.studies: Dict[str, str] = {}
        self.course_codes: Dict[str, str] = {}
        self.subfield_of: List[Tuple[str, str]] = []
        self.mandatory_prereqs: List[Tuple[str, str]] = []
        self.recommended_prereqs: List[Tuple[str, str]] = []
        self.explicit_exclusions: Set[Tuple[str, str, str]] = set()
        self.course_studies: Dict[str, List[str]] = {}
        self.source_docs: Dict[str, str] = {}
        self.source_valid_until: Dict[str, int] = {}
        self.entity_labels: Dict[str, str] = {}

        self._index_from_rdf()

    def _index_from_rdf(self) -> None:
        """Read all entities, relations, provenance, and exclusions from self.kg."""
        for c in self.kg.subjects(RDF.type, EX.Course):
            name = _local_name(c)
            self.courses.add(name)
            code = self.kg.value(c, EX.courseCode)
            if code is not None:
                self.course_codes[name] = str(code)
            lbl = self.kg.value(c, RDFS.label)
            if lbl is not None:
                self.entity_labels[name] = str(lbl)

        for d in self.kg.subjects(RDF.type, EX.Domain):
            name = _local_name(d)
            self.domains.add(name)
            lbl = self.kg.value(d, RDFS.label)
            if lbl is not None:
                self.entity_labels[name] = str(lbl)

        for st in self.kg.subjects(RDF.type, EX.Study):
            name = _local_name(st)
            title = self.kg.value(st, EX.title)
            year = self.kg.value(st, EX.publicationYear)
            if title is not None and year is not None:
                self.studies[name] = f"{title} ({year})"
            elif title is not None:
                self.studies[name] = str(title)
            else:
                self.studies[name] = name

        for sub, sup in self.kg.subject_objects(EX.subfieldOf):
            self.subfield_of.append((_local_name(sub), _local_name(sup)))

        for prereq, tgt in self.kg.subject_objects(EX.mandatoryPrerequisiteFor):
            self.mandatory_prereqs.append((_local_name(prereq), _local_name(tgt)))

        for prereq, tgt in self.kg.subject_objects(EX.recommendedPrerequisiteFor):
            self.recommended_prereqs.append((_local_name(prereq), _local_name(tgt)))

        for excl in self.kg.subjects(RDF.type, EX.ExplicitExclusion):
            es = self.kg.value(excl, EX.excludedSubject)
            ep = self.kg.value(excl, EX.excludedPredicate)
            eo = self.kg.value(excl, EX.excludedObject)
            if es is not None and ep is not None and eo is not None:
                self.explicit_exclusions.add((_local_name(es), _local_name(ep), _local_name(eo)))

        for rel in (EX.investigatedIn, EX.discussedIn):
            for concept, st in self.kg.subject_objects(rel):
                cname = _local_name(concept)
                sname = _local_name(st)
                self.course_studies.setdefault(cname, [])
                if sname not in self.course_studies[cname]:
                    self.course_studies[cname].append(sname)

        for ent in self.kg.subjects(RDF.type, PROV.Entity):
            key = f"ex:{_local_name(ent)}"
            excerpt = self.kg.value(ent, EX.excerpt)
            lbl = self.kg.value(ent, RDFS.label)
            if excerpt is not None:
                self.source_docs[key] = str(excerpt)
            elif lbl is not None:
                self.source_docs[key] = str(lbl)
            valid_until = self.kg.value(ent, EX.validUntil)
            if valid_until is not None:
                self.source_valid_until[key] = int(valid_until)

    # ------------------------------------------------------------------
    # Stage A: Real W3C SHACL Validation via pySHACL + RDFLib
    # ------------------------------------------------------------------
    def validate_base_kg(self) -> Tuple[bool, List[str]]:
        """Validate the loaded base curriculum.ttl against shapes.ttl and ontology.owl."""
        conforms, results_graph, _ = pyshacl.validate(
            self.kg,
            shacl_graph=self.shacl_graph,
            ont_graph=self.ont_graph,
            inference="rdfs",
            abort_on_first=False,
        )
        violations = [str(m) for m in results_graph.objects(None, SH.resultMessage)]
        return bool(conforms), violations

    def _build_candidate_graph(self, claim: CandidateClaim) -> Graph:
        """Clone loaded KG and materialize the CandidateClaim as RDF triples."""
        cand_graph = Graph()
        for triple in self.kg:
            cand_graph.add(triple)

        claim_node = EX[f"CandidateClaim_{claim.claim_id.replace(' ', '_')}"]

        if claim.predicate in ("mandatoryPrerequisiteFor", "recommendedPrerequisiteFor", "prerequisiteFor"):
            cand_graph.add((claim_node, RDF.type, EX.PrerequisiteClaim))
            cand_graph.add((claim_node, EX.prerequisiteCourse, _resolve_ex_uri(claim.subject)))
            cand_graph.add((claim_node, EX.targetCourse, _resolve_ex_uri(claim.obj)))
            level = claim.requirement_level
            if level is None and claim.predicate == "mandatoryPrerequisiteFor":
                level = "mandatory"
            elif level is None and claim.predicate == "recommendedPrerequisiteFor":
                level = "recommended"
            if level is not None:
                cand_graph.add((claim_node, EX.requirementLevel, Literal(level)))
        elif claim.predicate == "subfieldOf":
            cand_graph.add((claim_node, RDF.type, EX.SubfieldClaim))
            cand_graph.add((claim_node, EX.claimSubject, _resolve_ex_uri(claim.subject)))
            cand_graph.add((claim_node, EX.claimObject, _resolve_ex_uri(claim.obj)))
        elif claim.predicate == "courseCode":
            cand_graph.add((claim_node, RDF.type, EX.CourseCodeClaim))
            cand_graph.add((claim_node, EX.claimSubject, _resolve_ex_uri(claim.subject)))
            cand_graph.add((claim_node, EX.claimLiteralObject, Literal(claim.obj)))
        else:
            cand_graph.add((claim_node, RDF.type, EX.GeneralClaim))
            cand_graph.add((claim_node, EX.claimSubject, _resolve_ex_uri(claim.subject)))
            cand_graph.add((claim_node, EX.claimPredicate, _resolve_ex_uri(claim.predicate)))

        if claim.source_entity:
            cand_graph.add((claim_node, PROV.wasDerivedFrom, _resolve_ex_uri(claim.source_entity)))
        if claim.generated_by:
            cand_graph.add((claim_node, PROV.wasGeneratedBy, _resolve_ex_uri(claim.generated_by)))

        return cand_graph

    def validate_shacl(self, claim: CandidateClaim) -> Tuple[bool, List[str]]:
        """
        Execute real pySHACL validation against validation/shapes.ttl and ontology/ontology.owl.
        Crucially: syntactic/structural conformance != logical validity != factual truth.
        """
        cand_graph = self._build_candidate_graph(claim)
        conforms, results_graph, _ = pyshacl.validate(
            cand_graph,
            shacl_graph=self.shacl_graph,
            ont_graph=self.ont_graph,
            inference="rdfs",
            abort_on_first=False,
        )
        violations = [str(m) for m in results_graph.objects(None, SH.resultMessage)]
        return bool(conforms), violations

    # ------------------------------------------------------------------
    # Stage B: Bounded Deductive Transitivity & 1-2 Hop Prerequisite Traversal
    # ------------------------------------------------------------------
    def deductive_superfields(self, concept: str) -> List[Tuple[str, List[str]]]:
        """Compute transitive closure over explicit ex:subfieldOf edges loaded from RDF."""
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
        # 1. Structural gate (real pySHACL against shapes.ttl + ontology.owl)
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

        # 4. Explicit negative domain constraints loaded from curriculum.ttl
        if (claim.subject, claim.predicate, claim.obj) in self.explicit_exclusions:
            return VerificationResult(
                verdict="REFUTED",
                shacl_conforms=True,
                shacl_violations=[],
                reasoning_path=[f"Exclusion({claim.subject}, {claim.predicate}, {claim.obj})"],
                source_entity="ex:RegistrarCatalog2026",
                source_excerpt=self.source_docs["ex:RegistrarCatalog2026"],
                explanation=(
                    "pySHACL passed (both endpoints are valid Courses with provenance), "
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

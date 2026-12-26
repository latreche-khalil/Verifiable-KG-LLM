"""
pipeline.py
Minimal Reference Implementation of a Verifiable KG-LLM Pipeline:
  User Question -> Claim Extraction (Deterministic RuleBasedClaimExtractor by default;
                                     optional OpenAI-compatible/local LLM via --llm-endpoint)
  -> KG Lookup (RDFLib over curriculum.ttl + ontology.owl)
  -> Real W3C SHACL Gate (pySHACL over validation/shapes.ttl)
  -> Signature & Freshness Checks -> Minimal Symbolic Reasoning
  -> PROV-O Provenance -> Evidence Verification (with negation & out-of-domain handling)
  -> Valid (Answer + Source) OR Refuted/Unknown/OutOfDomain (Veto/Abstention + Explanation)

Honesty & scope note:
  The default extractor is a deterministic rule-based parser (NOT an LLM) so that
  all tests run reproducibly without API keys or GPU hardware. Pass --llm-endpoint
  (e.g., local Ollama http://localhost:11434/v1) to swap in a real LLM extractor.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reasoning.reasoner import CandidateClaim, CurriculumReasoner
from provenance.provenance import build_certificate

NEGATION_RE = re.compile(r"\b(?:not|never|no|isn't|isnt|aren't|arent|doesn't|doesnt|don't|dont)\b", re.IGNORECASE)
DOMAIN_RELATION_TERMS = (
    "prerequisite",
    "prereq",
    "subfield",
    "course code",
    "syllabus",
    "require",
)


def _camel_to_words(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", " ", name).lower()


def _build_entity_aliases(reasoner: CurriculumReasoner) -> List[Tuple[str, str]]:
    """Build sorted (longest-first) phrase -> local entity ID aliases from the loaded RDF graph."""
    aliases: Dict[str, str] = {}
    for name in sorted(reasoner.courses | reasoner.domains):
        aliases[name.lower()] = name
        aliases[_camel_to_words(name)] = name
        lbl = reasoner.entity_labels.get(name)
        if lbl:
            aliases[lbl.lower()] = name
    # Add short domain aliases directly tied to RDF entities
    if "ArtificialIntelligence" in reasoner.domains:
        aliases["ai"] = "ArtificialIntelligence"
    if "MachineLearning" in reasoner.courses:
        aliases["ml"] = "MachineLearning"
    if "DeepLearning" in reasoner.courses:
        aliases["dl"] = "DeepLearning"
    return sorted(aliases.items(), key=lambda kv: len(kv[0]), reverse=True)


def _find_mentioned_entities(question_lower: str, reasoner: CurriculumReasoner) -> List[Tuple[int, str]]:
    """Find indexed KG entities mentioned in the question, ordered by position of appearance."""
    hits: List[Tuple[int, str]] = []
    used_spans: List[Tuple[int, int]] = []
    for phrase, entity in _build_entity_aliases(reasoner):
        pattern = re.compile(r"\b" + re.escape(phrase) + r"\b", re.IGNORECASE)
        for m in pattern.finditer(question_lower):
            span = m.span()
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in used_spans):
                continue
            used_spans.append(span)
            hits.append((span[0], entity))
    hits.sort(key=lambda x: x[0])
    # Deduplicate preserving order
    seen = set()
    ordered: List[Tuple[int, str]] = []
    for pos, ent in hits:
        if ent not in seen:
            seen.add(ent)
            ordered.append((pos, ent))
    return ordered


def _extract_unindexed_subject(question: str, relation_phrase: str) -> Optional[str]:
    """Attempt to extract an unindexed candidate course/concept before a curriculum relation phrase."""
    m = re.search(
        r"\b(?:is|are|does|was)\s+([A-Za-z][A-Za-z0-9\s\-]{1,40}?)\s+(?:not\s+)?(?:a\s+|an\s+|the\s+)?"
        + re.escape(relation_phrase),
        question,
        re.IGNORECASE,
    )
    if m:
        raw = m.group(1).strip(" ?.,:")
        raw = re.sub(r"\b(?:mandatory|recommended|required|optional|direct)\b", "", raw, flags=re.IGNORECASE).strip()
        if raw:
            return "".join(part.capitalize() for part in re.split(r"[\s\-]+", raw) if part)
    return None


def extract_claim_from_question(
    question: str,
    reasoner: Optional[CurriculumReasoner] = None,
) -> Dict[str, Any]:
    """
    Deterministic RuleBasedClaimExtractor (stand-in for an LLM structured extractor).
    Uses entities indexed from curriculum.ttl, detects explicit negation, and cleanly
    flags out-of-domain questions without fabricating placeholder entities.
    """
    if reasoner is None:
        reasoner = CurriculumReasoner()

    q = question.strip()
    q_lower = q.lower()
    negated = bool(NEGATION_RE.search(q_lower))
    entities = [e for _, e in _find_mentioned_entities(q_lower, reasoner)]
    has_relation_term = any(term in q_lower for term in DOMAIN_RELATION_TERMS)

    # 1. Clean out-of-domain abstention (no indexed entity AND no curriculum relation term)
    if not entities and not has_relation_term:
        return {
            "mode": "out_of_domain",
            "extractor": "rule-based (deterministic)",
            "negated": negated,
            "reason": (
                "No G_curriculum entity or curriculum relation was found in the question; "
                "abstaining rather than guessing outside the indexed domain."
            ),
        }

    # 2. Open prerequisite listing query: "What are the prerequisites for Deep Learning?"
    if (
        re.search(r"\bwhat\b", q_lower)
        and ("prerequisite" in q_lower or "prereq" in q_lower)
        and not negated
        and len(entities) == 1
        and entities[0] in reasoner.courses
    ):
        return {
            "mode": "query_prereqs",
            "extractor": "rule-based (deterministic)",
            "target": entities[0],
            "negated": False,
        }

    # 3. Course code lookup query: "What is the course code for X?"
    match_code = re.search(r"course\s+code\s+for\s+([A-Za-z][A-Za-z0-9\s\-]*)", q, re.IGNORECASE)
    if match_code:
        if entities:
            subj = entities[0]
        else:
            raw_subj = match_code.group(1).strip(" ?.,:")
            subj = "".join(p.capitalize() for p in re.split(r"[\s\-]+", raw_subj) if p)
        if subj not in reasoner.courses:
            return {
                "mode": "unindexed_entity",
                "extractor": "rule-based (deterministic)",
                "subject": subj,
                "predicate": "courseCode",
                "obj": "UNKNOWN",
                "negated": negated,
                "reason": (
                    f"Entity '{subj}' is not indexed in curriculum.ttl; under the Open-World "
                    "Assumption, neither its course code nor absence can be asserted."
                ),
            }
        return {
            "mode": "verify_claim",
            "extractor": "rule-based (deterministic)",
            "negated": negated,
            "claim": CandidateClaim(
                claim_id=f"Q_CODE_{subj}",
                subject=subj,
                predicate="courseCode",
                obj=reasoner.course_codes.get(subj, "UNKNOWN"),
                source_entity="ex:RegistrarCatalog2026",
                generated_by="ex:RuleBasedExtractor_v1",
            ),
        }

    # 4. Subfield verification: "Is X (not) a subfield of Y?"
    if "subfield" in q_lower:
        if len(entities) >= 2:
            subj, obj = entities[0], entities[1]
            return {
                "mode": "verify_claim",
                "extractor": "rule-based (deterministic)",
                "negated": negated,
                "claim": CandidateClaim(
                    claim_id=f"Q_SUB_{subj}_{obj}",
                    subject=subj,
                    predicate="subfieldOf",
                    obj=obj,
                    source_entity="ex:Syllabus2026",
                    generated_by="ex:RuleBasedExtractor_v1",
                ),
            }
        unidx = _extract_unindexed_subject(q, "subfield")
        return {
            "mode": "unindexed_entity",
            "extractor": "rule-based (deterministic)",
            "subject": unidx or "UnindexedConcept",
            "predicate": "subfieldOf",
            "obj": entities[0] if entities else "UnindexedTarget",
            "negated": negated,
            "reason": (
                f"Entity '{unidx or 'requested concept'}' is not indexed in curriculum.ttl; "
                "under the Open-World Assumption, abstaining instead of guessing."
            ),
        }

    # 5. Prerequisite claim verification: "Is X (not) a mandatory/recommended prerequisite for Y?"
    if "prerequisite" in q_lower or "prereq" in q_lower or "require" in q_lower:
        if "recommended" in q_lower and "mandatory" not in q_lower:
            pred, level = "recommendedPrerequisiteFor", "recommended"
        else:
            pred, level = "mandatoryPrerequisiteFor", "mandatory"

        if len(entities) >= 2:
            subj, obj = entities[0], entities[1]
            return {
                "mode": "verify_claim",
                "extractor": "rule-based (deterministic)",
                "negated": negated,
                "claim": CandidateClaim(
                    claim_id=f"Q_{subj}_{obj}_{level.upper()}",
                    subject=subj,
                    predicate=pred,
                    obj=obj,
                    requirement_level=level,
                    source_entity="ex:Syllabus2026",
                    generated_by="ex:RuleBasedExtractor_v1",
                ),
            }

        unidx = _extract_unindexed_subject(q, "prerequisite") or _extract_unindexed_subject(q, "prereq")
        target = entities[0] if entities else "UnindexedTarget"
        return {
            "mode": "unindexed_entity",
            "extractor": "rule-based (deterministic)",
            "subject": unidx or "UnindexedCourse",
            "predicate": pred,
            "obj": target,
            "negated": negated,
            "reason": (
                f"Entity '{unidx or 'requested course'}' is not indexed in curriculum.ttl; "
                "under the Open-World Assumption, absence of an entry does not prove truth or negation."
            ),
        }

    # 6. Mentioned a known entity without a supported relation -> honest abstention
    return {
        "mode": "out_of_domain",
        "extractor": "rule-based (deterministic)",
        "negated": negated,
        "reason": (
            f"Question references {entities}, but asks a relation not modeled in "
            "the curated G_curriculum ontology; abstaining under the Open-World Assumption."
        ),
    }


def extract_claim_via_llm(
    question: str,
    endpoint: str,
    model: str = "llama3.1",
    api_key: Optional[str] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    """
    Optional pluggable LLM extractor speaking to any OpenAI-compatible /chat/completions
    endpoint (e.g., local Ollama http://localhost:11434/v1, vLLM, or OpenAI).
    Returns the exact same structured dict consumed by the RDFLib + pySHACL verifier.
    """
    url = endpoint.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = url + "/chat/completions"

    system_prompt = (
        "You extract structured claims over the G_curriculum ontology.\n"
        "Respond with ONLY a valid JSON object matching:\n"
        '{"mode": "query_prereqs"|"verify_claim"|"out_of_domain"|"unindexed_entity", '
        '"target": str|null, "subject": str|null, '
        '"predicate": "mandatoryPrerequisiteFor"|"recommendedPrerequisiteFor"|"subfieldOf"|"courseCode"|null, '
        '"obj": str|null, "requirement_level": "mandatory"|"recommended"|null, '
        '"negated": bool, "reason": str|null}.\n'
        "Known entities: Python, LinearAlgebra, MachineLearning, DeepLearning, Biology, ArtificialIntelligence."
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": question},
        ],
        "temperature": 0.0,
    }
    headers = {"Content-Type": "application/json"}
    key = api_key or os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    content = data["choices"][0]["message"]["content"].strip()
    m = re.search(r"\{.*\}", content, re.DOTALL)
    parsed = json.loads(m.group(0) if m else content)
    mode = parsed.get("mode", "out_of_domain")
    negated = bool(parsed.get("negated", False))

    if mode == "verify_claim":
        return {
            "mode": "verify_claim",
            "extractor": f"llm ({model})",
            "negated": negated,
            "claim": CandidateClaim(
                claim_id="LLM_EXTRACTED_CLAIM",
                subject=str(parsed["subject"]),
                predicate=str(parsed["predicate"]),
                obj=str(parsed["obj"]),
                requirement_level=parsed.get("requirement_level"),
                source_entity="ex:Syllabus2026",
                generated_by="ex:LLMClaimExtractor_v1",
            ),
        }
    return {
        "mode": mode,
        "extractor": f"llm ({model})",
        "target": parsed.get("target"),
        "subject": parsed.get("subject"),
        "predicate": parsed.get("predicate"),
        "obj": parsed.get("obj"),
        "negated": negated,
        "reason": parsed.get("reason") or "LLM marked question outside G_curriculum scope.",
    }


def answer_question(
    question: str,
    reasoner: CurriculumReasoner,
    llm_endpoint: Optional[str] = None,
    llm_model: str = "llama3.1",
) -> Dict[str, Any]:
    if llm_endpoint:
        parsed = extract_claim_via_llm(question, endpoint=llm_endpoint, model=llm_model)
    else:
        parsed = extract_claim_from_question(question, reasoner=reasoner)

    extractor_label = parsed.get("extractor", "rule-based (deterministic)")
    mode = parsed["mode"]

    if mode == "out_of_domain":
        explanation = parsed.get("reason") or "Question falls outside the indexed G_curriculum domain."
        cert = build_certificate(
            claim_id="OUT_OF_DOMAIN",
            subject="NONE",
            predicate="NONE",
            obj="NONE",
            verdict="UNKNOWN_OUT_OF_DOMAIN",
            shacl_conforms=True,
            source_entity="ex:Syllabus2026",
            source_text=reasoner.source_docs["ex:Syllabus2026"],
            reasoning_path=[],
            explanation=explanation,
            activity="ex:RuleBasedExtractor_v1" if not llm_endpoint else "ex:LLMClaimExtractor_v1",
        )
        return {
            "question": question,
            "extractor": extractor_label,
            "decision": "ABSTAIN_OUT_OF_DOMAIN",
            "verdict": "UNKNOWN_OUT_OF_DOMAIN",
            "answer": explanation,
            "certificate": cert.to_prov_jsonld(),
        }

    if mode == "unindexed_entity":
        subj = parsed.get("subject", "UnindexedEntity")
        pred = parsed.get("predicate", "prerequisiteFor")
        obj = parsed.get("obj", "UNKNOWN")
        explanation = parsed.get("reason") or (
            f"Entity '{subj}' is not indexed in curriculum.ttl; abstaining under Open-World Assumption."
        )
        cert = build_certificate(
            claim_id=f"UNINDEXED_{subj}",
            subject=subj,
            predicate=pred,
            obj=obj,
            verdict="UNKNOWN",
            shacl_conforms=True,
            source_entity="ex:Syllabus2026",
            source_text=reasoner.source_docs["ex:Syllabus2026"],
            reasoning_path=[],
            explanation=explanation,
            activity="ex:RuleBasedExtractor_v1" if not llm_endpoint else "ex:LLMClaimExtractor_v1",
        )
        return {
            "question": question,
            "extractor": extractor_label,
            "decision": "ABSTAIN_WITH_EXPLANATION",
            "verdict": "UNKNOWN",
            "answer": explanation,
            "certificate": cert.to_prov_jsonld(),
        }

    if mode == "query_prereqs":
        target = parsed["target"]
        res = reasoner.query_prerequisites(target, max_hops=2)
        mandatory = [m["course"] for m in res["mandatory"]]
        recommended = [r["course"] for r in res["recommended"]]
        studies = [s["title"] for s in res["target_studies"]]
        cert = build_certificate(
            claim_id=f"PREREQ_{target}",
            subject=",".join(mandatory),
            predicate="mandatoryPrerequisiteFor",
            obj=target,
            verdict="SUPPORTED",
            shacl_conforms=True,
            source_entity="ex:Syllabus2026",
            source_text=reasoner.source_docs["ex:Syllabus2026"],
            reasoning_path=[p for m in res["mandatory"] for p in m["path"]],
            explanation=(
                f"Mandatory prerequisites for {target}: {mandatory}; "
                f"Recommended tooling: {recommended}; Related studies: {studies}."
            ),
            activity="ex:RuleBasedExtractor_v1" if not llm_endpoint else "ex:LLMClaimExtractor_v1",
        )
        return {
            "question": question,
            "extractor": extractor_label,
            "decision": "ANSWER_WITH_SOURCE",
            "verdict": "SUPPORTED",
            "answer": cert.explanation,
            "certificate": cert.to_prov_jsonld(),
        }

    claim: CandidateClaim = parsed["claim"]
    negated = bool(parsed.get("negated", False))
    ver = reasoner.verify_claim(claim)
    final_verdict = ver.verdict
    final_explanation = ver.explanation

    if negated and ver.verdict not in ("SHACL_REJECTED", "SIGNATURE_INVALID", "STALE_REVERIFY"):
        if ver.verdict == "SUPPORTED":
            final_verdict = "REFUTED"
            final_explanation = (
                f"Negated claim REFUTED: the positive relation ({claim.subject}, {claim.predicate}, {claim.obj}) "
                f"IS verified in G_curriculum. {ver.explanation}"
            )
        elif ver.verdict == "REFUTED":
            final_verdict = "SUPPORTED"
            final_explanation = (
                f"Negated claim SUPPORTED: the positive relation ({claim.subject}, {claim.predicate}, {claim.obj}) "
                f"is explicitly refuted in G_curriculum. {ver.explanation}"
            )
        else:
            final_verdict = "UNKNOWN"
            final_explanation = (
                f"Open-World abstention on negated claim: absence of ({claim.subject}, {claim.predicate}, {claim.obj}) "
                "in G_curriculum does NOT prove negation (Not Found != False)."
            )

    cert = build_certificate(
        claim_id=claim.claim_id + ("_NEG" if negated else ""),
        subject=claim.subject,
        predicate=("NOT_" if negated else "") + claim.predicate,
        obj=claim.obj,
        verdict=final_verdict,
        shacl_conforms=ver.shacl_conforms,
        source_entity=ver.source_entity,
        source_text=ver.source_excerpt or question,
        reasoning_path=ver.reasoning_path,
        explanation=final_explanation,
        activity="ex:RuleBasedExtractor_v1" if not llm_endpoint else "ex:LLMClaimExtractor_v1",
    )

    if final_verdict == "SUPPORTED":
        decision = "ANSWER_WITH_SOURCE"
    elif final_verdict in ("REFUTED", "SIGNATURE_INVALID"):
        decision = "VETO_AND_REFUTE"
    else:
        decision = "ABSTAIN_WITH_EXPLANATION"

    return {
        "question": question,
        "extractor": extractor_label,
        "decision": decision,
        "verdict": final_verdict,
        "answer": final_explanation,
        "certificate": cert.to_prov_jsonld(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Minimal Verifiable KG-LLM Pipeline (RDFLib + pySHACL)")
    parser.add_argument("question", nargs="*", help="Natural-language question over G_curriculum")
    parser.add_argument("--json", action="store_true", help="Emit full PROV-O JSON-LD evidence output")
    parser.add_argument(
        "--llm-endpoint",
        default=None,
        help="Optional OpenAI-compatible /chat/completions base URL (e.g. http://localhost:11434/v1)",
    )
    parser.add_argument("--llm-model", default="llama3.1", help="Model name for --llm-endpoint (default: llama3.1)")
    args = parser.parse_args()

    reasoner = CurriculumReasoner()
    demo_questions = (
        [" ".join(args.question)]
        if args.question
        else [
            "What are the prerequisites for Deep Learning?",
            "Is Linear Algebra NOT a mandatory prerequisite for Deep Learning?",
            "Is Python a mandatory prerequisite for Biology?",
            "Is Calculus NOT a mandatory prerequisite for Deep Learning?",
            "What is the capital of France?",
        ]
    )

    for q in demo_questions:
        out = answer_question(q, reasoner, llm_endpoint=args.llm_endpoint, llm_model=args.llm_model)
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            cert = out["certificate"]
            print("=" * 78)
            print(f"Question   : {out['question']}")
            print(f"Extractor  : {out['extractor']}")
            print(f"Decision   : {out['decision']} | Verdict: {out['verdict']} | pySHACL: {cert['ex:shaclConforms']}")
            print(f"Answer     : {out['answer']}")
            print(f"Source     : {cert['prov:wasDerivedFrom']['@id']}")
            print(f"SHA-256    : {cert['prov:wasDerivedFrom']['ex:sha256'][:24]}...")
            if cert["ex:reasoningPath"]:
                print(f"Path       : {' -> '.join(cert['ex:reasoningPath'])}")


if __name__ == "__main__":
    main()

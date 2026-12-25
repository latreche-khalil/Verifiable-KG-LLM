"""
pipeline.py
Minimal Reference Implementation of a Verifiable KG-LLM Pipeline:
  User Question -> (LLM/Parser) Claim Extraction -> KG Lookup
  -> Structural SHACL Gate -> Signature & Freshness Checks -> Minimal Symbolic Reasoning
  -> PROV-O Provenance -> Evidence Verification
  -> Valid (Answer + Source) OR Refuted/Unknown/Stale (Veto/Abstention + Explanation)

Scope note: Zero-dependency educational prototype; see README.md for explicit limits.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reasoning.reasoner import CandidateClaim, CurriculumReasoner
from provenance.provenance import build_certificate


def extract_claim_from_question(question: str) -> Dict[str, Any]:
    """
    Lightweight deterministic stand-in for an LLM structured claim extractor.
    In production, an LLM with JSON-schema prompting fills this exact interface.
    """
    q = question.strip().lower()

    if "what" in q and "prerequisite" in q and "deep learning" in q:
        return {"mode": "query_prereqs", "target": "DeepLearning"}

    if "subfield" in q and "deep learning" in q and "artificial intelligence" in q:
        return {
            "mode": "verify_claim",
            "claim": CandidateClaim(
                claim_id="Q_DL_AI",
                subject="DeepLearning",
                predicate="subfieldOf",
                obj="ArtificialIntelligence",
                source_entity="ex:Syllabus2026",
                generated_by="ex:LLMClaimExtractor_v1",
            ),
        }

    if "python" in q and "mandatory" in q and "deep learning" in q:
        return {
            "mode": "verify_claim",
            "claim": CandidateClaim(
                claim_id="Q_PY_DL_MAND",
                subject="Python",
                predicate="mandatoryPrerequisiteFor",
                obj="DeepLearning",
                requirement_level="mandatory",
                source_entity="ex:Syllabus2026",
                generated_by="ex:LLMClaimExtractor_v1",
            ),
        }

    if "linear algebra" in q and "mandatory" in q and "deep learning" in q:
        return {
            "mode": "verify_claim",
            "claim": CandidateClaim(
                claim_id="Q_LA_DL_MAND",
                subject="LinearAlgebra",
                predicate="mandatoryPrerequisiteFor",
                obj="DeepLearning",
                requirement_level="mandatory",
                source_entity="ex:Syllabus2026",
                generated_by="ex:LLMClaimExtractor_v1",
            ),
        }

    if "python" in q and "biology" in q:
        return {
            "mode": "verify_claim",
            "claim": CandidateClaim(
                claim_id="Q_PY_BIO",
                subject="Python",
                predicate="mandatoryPrerequisiteFor",
                obj="Biology",
                requirement_level="mandatory",
                source_entity="ex:Syllabus2026",
                generated_by="ex:LLMClaimExtractor_v1",
            ),
        }

    # Unindexed / out-of-coverage query -> demonstrates Open-World Abstention
    match_code = re.search(r"code\s+for\s+([a-zA-Z]+)", question)
    subj = match_code.group(1) if match_code else "QuantumComputing"
    return {
        "mode": "verify_claim",
        "claim": CandidateClaim(
            claim_id="Q_UNINDEXED",
            subject=subj,
            predicate="prerequisiteFor",
            obj="DeepLearning",
            source_entity="ex:UserQueryContext",
            generated_by="ex:LLMClaimExtractor_v1",
        ),
    }


def answer_question(question: str, reasoner: CurriculumReasoner) -> Dict[str, Any]:
    parsed = extract_claim_from_question(question)

    if parsed["mode"] == "query_prereqs":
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
        )
        return {
            "question": question,
            "decision": "ANSWER_WITH_SOURCE",
            "answer": cert.explanation,
            "certificate": cert.to_prov_jsonld(),
        }

    claim: CandidateClaim = parsed["claim"]
    ver = reasoner.verify_claim(claim)
    cert = build_certificate(
        claim_id=claim.claim_id,
        subject=claim.subject,
        predicate=claim.predicate,
        obj=claim.obj,
        verdict=ver.verdict,
        shacl_conforms=ver.shacl_conforms,
        source_entity=ver.source_entity,
        source_text=ver.source_excerpt or question,
        reasoning_path=ver.reasoning_path,
        explanation=ver.explanation,
    )

    if ver.verdict == "SUPPORTED":
        decision = "ANSWER_WITH_SOURCE"
    elif ver.verdict in ("REFUTED", "SIGNATURE_INVALID"):
        decision = "VETO_AND_REFUTE"
    else:
        decision = "ABSTAIN_WITH_EXPLANATION"

    return {
        "question": question,
        "decision": decision,
        "verdict": ver.verdict,
        "shacl_conforms": ver.shacl_conforms,
        "explanation": ver.explanation,
        "certificate": cert.to_prov_jsonld(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Minimal Reference Implementation of a Verifiable KG-LLM Pipeline."
    )
    parser.add_argument(
        "question",
        nargs="?",
        default=None,
        help='Optional single question, e.g. "Is Python a mandatory prerequisite for Biology?"',
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the full W3C PROV-O JSON-LD evidence certificate with SHA-256 and HMAC signature.",
    )
    args = parser.parse_args()

    reasoner = CurriculumReasoner()
    if args.question:
        out = answer_question(args.question, reasoner)
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"Question : {out['question']}")
            print(f"Decision : {out['decision']}")
            print(f"Detail   : {out.get('answer') or out.get('explanation')}")
            print(f"Source   : {out['certificate']['prov:wasDerivedFrom']['@id']} "
                  f"(sha256: {out['certificate']['prov:wasDerivedFrom']['ex:sha256']})")
        return

    sample_questions = [
        "What are the prerequisites for Deep Learning?",
        "Is Deep Learning a subfield of Artificial Intelligence?",
        "Is Linear Algebra a mandatory prerequisite for Deep Learning?",
        "Is Python a mandatory prerequisite for Deep Learning?",
        "Is Python a mandatory prerequisite for Biology?",
        "Is QuantumComputing a prerequisite for Deep Learning?",
    ]
    print("=" * 76)
    print("Verifiable-KG-LLM End-to-End Pipeline Demonstration")
    print("=" * 76)
    for idx, q in enumerate(sample_questions, 1):
        out = answer_question(q, reasoner)
        print(f"\n[{idx}] Question: {q}")
        print(f"    Decision : {out['decision']}")
        print(f"    Detail   : {out.get('answer') or out.get('explanation')}")
        print(f"    Source   : {out['certificate']['prov:wasDerivedFrom']['@id']} "
              f"(sha256: {out['certificate']['prov:wasDerivedFrom']['ex:sha256'][:16]}...)")
        if args.json:
            print(json.dumps(out["certificate"], indent=4))


if __name__ == "__main__":
    main()

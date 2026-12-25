"""
evaluation/test_verifiable_kg_llm.py
Standard unittest / pytest-compatible test suite covering all 12 curated unit
scenarios plus W3C PROV-O JSON-LD & SHA-256 certificate verification.

Run with standard library unittest:
    python -m unittest discover -s evaluation -v
Or with pytest (if installed):
    pytest -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline import answer_question
from provenance.provenance import build_certificate, sign_payload, verify_signature
from reasoning.reasoner import CandidateClaim, CurriculumReasoner


class TestVerifiableKGLLMPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.reasoner = CurriculumReasoner()

    def test_01_transitive_deduction_dl_to_ai(self) -> None:
        claim = CandidateClaim("T1", "DeepLearning", "subfieldOf", "ArtificialIntelligence", None, "ex:Syllabus2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "SUPPORTED")

    def test_02_direct_mandatory_la_to_dl(self) -> None:
        claim = CandidateClaim("T2", "LinearAlgebra", "mandatoryPrerequisiteFor", "DeepLearning", "mandatory", "ex:Syllabus2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "SUPPORTED")

    def test_03_direct_mandatory_ml_to_dl(self) -> None:
        claim = CandidateClaim("T3", "MachineLearning", "mandatoryPrerequisiteFor", "DeepLearning", "mandatory", "ex:Syllabus2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "SUPPORTED")

    def test_04_recommended_tooling_python_to_dl(self) -> None:
        claim = CandidateClaim("T4", "Python", "recommendedPrerequisiteFor", "DeepLearning", "recommended", "ex:Syllabus2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "SUPPORTED")

    def test_05_contradictory_functional_course_code(self) -> None:
        claim = CandidateClaim("T5", "MachineLearning", "courseCode", "CS999", None, "ex:RegistrarCatalog2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "REFUTED")

    def test_06_contradictory_mandatory_vs_recommended_clash(self) -> None:
        claim = CandidateClaim("T6", "Python", "mandatoryPrerequisiteFor", "DeepLearning", "mandatory", "ex:Syllabus2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "REFUTED")

    def test_07_missing_provenance_shacl_rejected(self) -> None:
        claim = CandidateClaim("T7", "LinearAlgebra", "mandatoryPrerequisiteFor", "DeepLearning", "mandatory", None, None)
        res = self.reasoner.verify_claim(claim)
        self.assertFalse(res.shacl_conforms)
        self.assertEqual(res.verdict, "SHACL_REJECTED")

    def test_08_shacl_valid_but_factually_false_python_biology(self) -> None:
        claim = CandidateClaim("T8", "Python", "mandatoryPrerequisiteFor", "Biology", "mandatory", "ex:Syllabus2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        # Key scientific demonstration: Syntactic Validity != Logical Validity != Factual Truth
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "REFUTED")

    def test_09_unknown_fact_open_world_abstention(self) -> None:
        claim = CandidateClaim("T9", "LinearAlgebra", "recommendedPrerequisiteFor", "Biology", "recommended", "ex:Syllabus2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "UNKNOWN")

    def test_10_invalid_tampered_signature(self) -> None:
        claim = CandidateClaim(
            "T10", "LinearAlgebra", "mandatoryPrerequisiteFor", "DeepLearning",
            "mandatory", "ex:Syllabus2026", "ex:Pipe", signature="deadbeef0000tampered"
        )
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "SIGNATURE_INVALID")

    def test_11_incorrect_entity_extraction_wrong_class_and_typo(self) -> None:
        claim = CandidateClaim("T11", "Study1", "mandatoryPrerequisiteFor", "DeepLearnng", "mandatory", "ex:Syllabus2026", "ex:Pipe")
        res = self.reasoner.verify_claim(claim)
        self.assertFalse(res.shacl_conforms)
        self.assertEqual(res.verdict, "SHACL_REJECTED")

    def test_12_stale_knowledge_graph_provenance(self) -> None:
        claim = CandidateClaim(
            "T12", "LinearAlgebra", "mandatoryPrerequisiteFor", "MachineLearning",
            "mandatory", "ex:Syllabus2019", "ex:Pipe", as_of_year=2026
        )
        res = self.reasoner.verify_claim(claim)
        self.assertTrue(res.shacl_conforms)
        self.assertEqual(res.verdict, "STALE_REVERIFY")

    def test_13_prov_o_jsonld_certificate_and_sha256_integrity(self) -> None:
        out = answer_question("Is Python a mandatory prerequisite for Biology?", self.reasoner)
        self.assertEqual(out["decision"], "VETO_AND_REFUTE")
        cert = out["certificate"]
        self.assertIn("prov:wasDerivedFrom", cert)
        sha = cert["prov:wasDerivedFrom"]["ex:sha256"]
        sig = cert["prov:wasDerivedFrom"]["ex:hmacSignature"]
        self.assertEqual(len(sha), 64)
        self.assertEqual(len(sig), 64)
        source_text = self.reasoner.source_docs["ex:RegistrarCatalog2026"]
        self.assertTrue(verify_signature(source_text, sig))
        self.assertFalse(verify_signature(source_text + " tampered", sig))


if __name__ == "__main__":
    unittest.main(verbosity=2)

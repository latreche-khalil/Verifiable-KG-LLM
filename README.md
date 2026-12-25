# Verifiable-KG-LLM

[![CI](https://github.com/latreche-khalil/Verifiable-KG-LLM/actions/workflows/ci.yml/badge.svg)](https://github.com/latreche-khalil/Verifiable-KG-LLM/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/Code_License-MIT-blue.svg)](LICENSE)
[![Monograph: CC BY 4.0](https://img.shields.io/badge/Monograph_License-CC_BY_4.0-801c2a.svg)](https://creativecommons.org/licenses/by/4.0/)

**Minimal Reference Implementation of a Verifiable KG–LLM Pipeline** (v1.0.0) accompanying the independent technical monograph / literature survey:
*Verifiable Neuro-Symbolic AI and Knowledge Graphs Across the Evolving Web* (Version 1.0, CC BY 4.0) — **Khalil Latreche** ([ORCID: 0009-0001-1830-9482](https://orcid.org/0009-0001-1830-9482), University of 20 August 1955 – Skikda, Algeria).

- **Read the Monograph (61-page PDF, Version 1.0):** [`monograph/Latreche_2026_Verifiable_NeuroSymbolic_AI_v1.0.pdf`](monograph/Latreche_2026_Verifiable_NeuroSymbolic_AI_v1.0.pdf)
- **LaTeX Source & Figures:** [`monograph/monograph_simplified_60p.tex`](monograph/monograph_simplified_60p.tex) and [`monograph/figures/`](monograph/figures/)

> **Core Engineering Principle Demonstrated:**
> `Syntactic Validity ≠ Logical Validity ≠ Factual Truth`

## End-to-End Architecture

```text
         User Question
               |
               v
         LLM / Parser
       (Claim Extraction)
               |
               v
        Knowledge Graph
       (curriculum.ttl +
         ontology.owl)
               |
               v
     Structural SHACL Gate
      (Schema & PROV-O only)
               |
               v
    Integrity & Freshness Gate
   (Signature + Temporal ValidUntil)
               |
               v
     Minimal Symbolic Reasoning
   (Transitive subfieldOf, Functional
     Code, Mandatory vs. Recommended)
               |
               v
        PROV-O Provenance
    (JSON-LD + SHA-256 + HMAC)
               |
               v
      Evidence Verification
               |
        +------+------+
        |             |
      Valid      Unknown / Stale / Refuted
        |             |
     Answer      Abstention / Veto
    + Source     + Explanation
```

## Project Layout

```text
Verifiable-KG-LLM/
├── .github/workflows/
│   └── ci.yml                  # GitHub Actions CI (Python 3.10 & 3.12 verification)
├── monograph/
│   ├── Latreche_2026_Verifiable_NeuroSymbolic_AI_v1.0.pdf  # Final 61-page Monograph (CC BY 4.0)
│   ├── monograph_simplified_60p.tex                        # Full reproducible LaTeX source
│   └── figures/                                            # Minimalist editorial illustrations
├── knowledge_graph/
│   └── curriculum.ttl          # G_curriculum in W3C RDF/Turtle + PROV-O
├── ontology/
│   └── ontology.owl            # OWL 2 classes, transitive subfieldOf, mandatory vs. recommended
├── validation/
│   └── shapes.ttl              # W3C SHACL structural & provenance shapes
├── queries/
│   ├── queries.sparql          # W3C SPARQL 1.1 queries over mandatoryPrerequisiteFor
│   ├── queries.cypher          # Neo4j openCypher queries over MANDATORY_PREREQ
│   └── queries.gql             # ISO/IEC 39075:2024 GQL queries over MANDATORY_PREREQ
├── reasoning/
│   └── reasoner.py             # Minimal reference verifier, structural gate & freshness/signature checks
├── provenance/
│   └── provenance.py           # W3C PROV-O JSON-LD Evidence Certificates + SHA-256 / HMAC helpers
├── evaluation/
│   ├── benchmarks.py           # 12 curated unit scenarios spanning 6 failure & epistemic modes
│   └── test_verifiable_kg_llm.py # Standard unittest / pytest test suite (13 tests)
├── pipeline.py                 # Runnable CLI & end-to-end Q&A verification pipeline
├── .gitignore                  # Excludes Python bytecode caches & editor artifacts
├── CITATION.cff                # Machine-readable software citation metadata (CFF 1.2.0)
├── LICENSE                     # MIT License
└── README.md
```

## Requirements & Quickstart (Reproducibility)

- **Environment:** Python **3.8+** (tested on Python 3.12; Windows/Linux/macOS).
- **Dependencies:** **None**: uses only the Python Standard Library (`argparse`, `dataclasses`, `hashlib`, `hmac`, `json`, `unittest`).

### 1. Clone & Run the End-to-End 6-Question Pipeline Demo

```bash
git clone https://github.com/latreche-khalil/Verifiable-KG-LLM.git
cd Verifiable-KG-LLM
python pipeline.py
```

### 2. Query a Single Question & Emit a W3C PROV-O JSON-LD Certificate

```bash
python pipeline.py "Is Python a mandatory prerequisite for Biology?" --json
```

**Sample Verified Output (SHACL passes syntactically, Domain Verification refutes factually):**

```json
{
  "question": "Is Python a mandatory prerequisite for Biology?",
  "decision": "VETO_AND_REFUTE",
  "verdict": "REFUTED",
  "shacl_conforms": true,
  "explanation": "SHACL passed (both endpoints are valid Courses with provenance), but Domain Verification REFUTED the claim against ex:RegistrarCatalog2026 (Syntactic Validity != Logical Validity != Factual Truth).",
  "certificate": {
    "@context": {
      "prov": "http://www.w3.org/ns/prov#",
      "ex": "https://univ-skikda.dz/curriculum#"
    },
    "@id": "ex:cert/Q_PY_BIO",
    "@type": ["prov:Entity", "ex:EvidenceCertificate"],
    "ex:verdict": "REFUTED",
    "ex:shaclConforms": true,
    "prov:wasDerivedFrom": {
      "@id": "ex:RegistrarCatalog2026",
      "ex:sha256": "e5dd64348f5cce32bbd9b80a70bb90d1ad827061c57d85c5f5ce9be9d1ea8fd0",
      "ex:hmacSignature": "37a5537b067f2ff184c5799a91f29ce0fed955421f5863ad6ef009af544fcd21"
    },
    "prov:wasGeneratedBy": "ex:VerifiableKGLLMPipeline_v1",
    "prov:wasAttributedTo": "ex:SymbolicVerificationGate"
  }
}
```

### 3. Run the Curated Benchmark & Automated Unit Test Suite

```bash
# Detailed 12-scenario evaluation report
python evaluation/benchmarks.py

# Standard Python unittest suite (13 tests: 12 scenarios + PROV-O/SHA-256 integrity)
python -m unittest discover -s evaluation -v

# Or with pytest (if installed)
pytest -v
```

## Scope, Limitations, and Standards-Conformance Roadmap

To maintain strict scientific and engineering accuracy, please note the explicit boundaries of this Version 1.0 reference prototype:

1. **Minimal Reference Implementation (Not a Full Standards Engine):** `reasoning/reasoner.py` is implemented in pure Python Standard Library to stay self-contained and easy to inspect. It executes a **bounded subset** of the ontology and shape specifications:
   - Structural typing (`ex:Course`, `ex:AcademicConcept`), `requirementLevel` enumeration, and mandatory `prov:wasDerivedFrom` / `prov:wasGeneratedBy` presence;
   - Demo HMAC-SHA256 signature verification and temporal `validUntil` staleness checks;
   - Transitive closure over `ex:subfieldOf`, functional `ex:courseCode` contradiction checks, explicit 1–2 hop `mandatoryPrerequisiteFor` vs. `recommendedPrerequisiteFor` traversal, explicit domain exclusions, and Open-World calibrated abstention.
   - **It is NOT a full W3C-conformant OWL 2 DL reasoner or SHACL processor** and has not been run against official W3C conformance suites.
2. **Evaluation Scope (`12/12` Curated Unit Scenarios):** Passing all 12 curated unit scenarios in `evaluation/benchmarks.py` (covering contradictory facts, missing provenance, invalid signatures, unknown facts, incorrect entity extraction, stale KG provenance, and the SHACL-valid-but-factually-false case `(Python, mandatoryPrerequisiteFor, Biology)`) confirms correct behavior on those modeled cases only, not universal soundness across arbitrary real-world queries.
3. **Recommended Next Steps for Production / Research Extensions:**
   - Parse and validate `knowledge_graph/curriculum.ttl`, `ontology/ontology.owl`, and `validation/shapes.ttl` directly with **`RDFLib`**, **`pySHACL`**, and a full **OWL 2 DL reasoner** (e.g., HermiT, Pellet, or Konclude);
   - Replace the demo HMAC key with asymmetric signatures (e.g., Ed25519 / W3C Verifiable Credentials);
   - Connect `extract_claim_from_question()` to live LLM structured outputs and run adversarial extraction & scale stress tests.

## Licensing & How to Cite

- **Code License:** [MIT License](LICENSE) (`© 2026 Khalil Latreche`). This repository uses only Python Standard Library modules.
- **Companion Monograph License:** Creative Commons Attribution 4.0 International (**CC BY 4.0**).
- **Citation:** See [`CITATION.cff`](CITATION.cff) for GitHub/Zenodo machine-readable citation metadata (Version `1.0.0`, ORCID `0009-0001-1830-9482`).

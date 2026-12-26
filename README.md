# Verifiable-KG-LLM

[![CI](https://github.com/latreche-khalil/Verifiable-KG-LLM/actions/workflows/ci.yml/badge.svg)](https://github.com/latreche-khalil/Verifiable-KG-LLM/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/Code_License-MIT-blue.svg)](LICENSE)
[![Monograph: CC BY 4.0](https://img.shields.io/badge/Monograph_License-CC_BY_4.0-801c2a.svg)](https://creativecommons.org/licenses/by/4.0/)

**Minimal Reference Implementation of a Verifiable KG–LLM Pipeline** (v1.0.0) accompanying the independent technical monograph / literature survey:
*Verifiable Neuro-Symbolic AI and Knowledge Graphs Across the Evolving Web* (Version 1.0, CC BY 4.0) — **Khalil Latreche** ([ORCID: 0009-0001-1830-9482](https://orcid.org/0009-0001-1830-9482), University of 20 August 1955 – Skikda, Algeria).

- **Read the Monograph (60-page PDF, Version 1.0):** [`monograph/Latreche_2026_Verifiable_NeuroSymbolic_AI_v1.0.pdf`](monograph/Latreche_2026_Verifiable_NeuroSymbolic_AI_v1.0.pdf)
- **LaTeX Source & Figures:** [`monograph/monograph_simplified_60p.tex`](monograph/monograph_simplified_60p.tex) and [`monograph/figures/`](monograph/figures/)

> **Core Engineering Principle Demonstrated:**
> `Syntactic Validity ≠ Logical Validity ≠ Factual Truth`

## End-to-End Architecture

```text
         User Question
               |
               v
       Claim Extraction
  (RuleBasedClaimExtractor by default;
   optional --llm-endpoint for live LLM)
               |
               v
        Knowledge Graph
   (RDFLib parses curriculum.ttl
         + ontology.owl)
               |
               v
      Real W3C SHACL Gate
   (pySHACL over shapes.ttl,
        RDFS inference)
               |
               v
    Integrity & Freshness Gate
   (Signature + Temporal ValidUntil)
               |
               v
     Bounded Symbolic Reasoning
   (Transitive subfieldOf, Functional
     Code, Mandatory vs. Recommended)
               |
               v
        PROV-O Provenance
    (JSON-LD + SHA-256 + HMAC)
               |
               v
      Evidence Verification
 (Negation & Out-of-Domain Handling)
               |
        +------+------+
        |             |
      Valid      Unknown / Out-of-Domain /
        |          Stale / Refuted
     Answer      Abstention or Veto
    + Source     + Explanation
```

## Project Layout

```text
Verifiable-KG-LLM/
├── .github/workflows/
│   └── ci.yml                  # GitHub Actions CI (Python 3.10 & 3.12 verification)
├── monograph/
│   ├── Latreche_2026_Verifiable_NeuroSymbolic_AI_v1.0.pdf  # Final 60-page Monograph (CC BY 4.0)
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
│   └── test_verifiable_kg_llm.py # Standard unittest / pytest test suite (19 tests)
├── pipeline.py                 # Runnable CLI (RuleBasedClaimExtractor + optional --llm-endpoint)
├── requirements.txt            # rdflib>=7.0.0 and pyshacl>=0.26.0
├── .gitignore                  # Excludes Python bytecode caches & editor artifacts
├── CITATION.cff                # Machine-readable software citation metadata (CFF 1.2.0)
├── LICENSE                     # MIT License
└── README.md
```

## Requirements & Quickstart (Reproducibility)

- **Environment:** Python **3.10+** (tested on Python 3.12; Windows/Linux/macOS).
- **Dependencies:** **`rdflib>=7.0.0`** and **`pyshacl>=0.26.0`** (`pip install -r requirements.txt`).

### 1. Install Dependencies & Run the End-to-End Pipeline Demo

```bash
git clone https://github.com/latreche-khalil/Verifiable-KG-LLM.git
cd Verifiable-KG-LLM
pip install -r requirements.txt
python pipeline.py
```

### 2. Query a Single Question (SHACL vs. Factual Truth, Negation, Out-of-Domain, or Live LLM)

```bash
# SHACL passes via pySHACL, Domain Verification refutes factually
python pipeline.py "Is Python a mandatory prerequisite for Biology?" --json

# Explicit negation handling
python pipeline.py "Is Linear Algebra NOT a mandatory prerequisite for Deep Learning?" --json

# Honest out-of-domain abstention (no fabricated placeholder entity)
python pipeline.py "What is the capital of France?" --json

# Optional: plug in a live local or OpenAI-compatible LLM claim extractor (e.g., Ollama)
python pipeline.py "Is Python mandatory for Deep Learning?" --llm-endpoint http://localhost:11434/v1 --llm-model llama3.1
```

**Sample Verified Output (pySHACL passes syntactically, Domain Verification refutes factually):**

```json
{
  "question": "Is Python a mandatory prerequisite for Biology?",
  "extractor": "rule-based (deterministic)",
  "decision": "VETO_AND_REFUTE",
  "verdict": "REFUTED",
  "answer": "pySHACL passed (both endpoints are valid Courses with provenance), but Domain Verification REFUTED the claim against ex:RegistrarCatalog2026 (Syntactic Validity != Logical Validity != Factual Truth).",
  "certificate": {
    "@context": {
      "prov": "http://www.w3.org/ns/prov#",
      "ex": "https://univ-skikda.dz/curriculum#"
    },
    "@id": "ex:cert/Q_Python_Biology_MANDATORY",
    "@type": ["prov:Entity", "ex:EvidenceCertificate"],
    "ex:verdict": "REFUTED",
    "ex:shaclConforms": true,
    "prov:wasDerivedFrom": {
      "@id": "ex:RegistrarCatalog2026",
      "ex:sha256": "<64-hex-sha256>",
      "ex:hmacSignature": "<64-hex-hmac>"
    },
    "prov:wasGeneratedBy": "ex:RuleBasedExtractor_v1",
    "prov:wasAttributedTo": "ex:SymbolicVerificationGate"
  }
}
```

### 3. Run the Curated Benchmark & Automated Unit Test Suite

```bash
# Detailed 12-scenario evaluation report
python evaluation/benchmarks.py

# Standard Python unittest suite (19 tests: 12 scenarios + RDFLib/pySHACL + SPARQL + negation + OOD + PROV-O/SHA-256)
python -m unittest discover -s evaluation -v

# Or with pytest (if installed)
pytest -v
```

## Scope, Limitations, and Standards-Conformance Roadmap

To maintain strict scientific and engineering accuracy, please note the explicit boundaries of this Version 1.0 reference prototype:

1. **Real RDFLib + pySHACL Backend (Bounded OWL Subset):** `reasoning/reasoner.py` loads all domain facts, provenance records, temporal validity windows (`ex:validUntil`), and explicit exclusions directly from `knowledge_graph/curriculum.ttl`, `ontology/ontology.owl`, and `validation/shapes.ttl` via **`RDFLib`**, and runs real W3C SHACL validation via **`pySHACL`** (`inference="rdfs"`). Transitive `ex:subfieldOf`, functional `ex:courseCode`, and 1–2 hop mandatory/recommended prerequisite checks run explicitly in Python over the loaded RDF graph.
   - **It is NOT a full OWL 2 DL tableau reasoner** (such as HermiT, Pellet, or Konclude).
2. **Honest Default Claim Extractor:** By default, `pipeline.py` uses a deterministic `RuleBasedClaimExtractor` (NOT an LLM) with negation detection and out-of-domain abstention so that tests run offline without API keys or GPU hardware. Pass `--llm-endpoint` to connect any OpenAI-compatible `/chat/completions` endpoint (e.g., Ollama, vLLM, or OpenAI) into the exact same `RDFLib` + `pySHACL` verification gate.
3. **Evaluation Scope (`19/19` Automated Tests; `12/12` Curated Benchmark Scenarios):** Passing these unit tests confirms expected behavior on the modeled cases only (including `curriculum.ttl` + `ontology.owl` + `shapes.ttl` loading, live `queries/queries.sparql` execution, negation, out-of-domain abstention, and the SHACL-valid-but-factually-false case `(Python, mandatoryPrerequisiteFor, Biology)`), not universal soundness across arbitrary real-world queries.
4. **Recommended Next Steps for Production / Research Extensions:**
   - Couple with a full **OWL 2 DL reasoner** (e.g., HermiT, Pellet, or Konclude) for complete axiom entailment and inconsistency checking;
   - Replace the demo HMAC key with asymmetric signatures (e.g., Ed25519 / W3C Verifiable Credentials);
   - Evaluate live LLM extractors on larger adversarial benchmarks.

## Licensing & How to Cite

- **Code License:** [MIT License](LICENSE) (`© 2026 Khalil Latreche`). Requires `rdflib>=7.0.0` and `pyshacl>=0.26.0` (MIT / Apache-2.0 compatible).
- **Companion Monograph License:** Creative Commons Attribution 4.0 International (**CC BY 4.0**).
- **Citation:** See [`CITATION.cff`](CITATION.cff) for GitHub/Zenodo machine-readable citation metadata (Version `1.0.0`, ORCID `0009-0001-1830-9482`).

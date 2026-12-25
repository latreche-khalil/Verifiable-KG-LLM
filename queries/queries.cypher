// =============================================================================
// Verifiable-KG-LLM: openCypher Queries over G_curriculum (Property Graph)
// Synchronized with Chapter 4 of monograph_simplified_60p.tex
// =============================================================================

// Query 1: 1- or 2-hop MANDATORY prerequisites for DeepLearning + supporting studies
MATCH (p:Course)-[:MANDATORY_PREREQ*1..2]->(:Course {name: "DeepLearning"})
OPTIONAL MATCH (p)-[:INVESTIGATED_IN|DISCUSSED_IN]->(s:Study)
RETURN DISTINCT p.name AS Prereq, s.title AS StudyTitle;

// Query 2: Recommended tooling prerequisites (strictly separated from mandatory)
MATCH (tool:Course)-[:RECOMMENDED_PREREQ]->(:Course {name: "DeepLearning"})
RETURN DISTINCT tool.name AS RecommendedTool;

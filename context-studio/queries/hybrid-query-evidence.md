# Context Studio hybrid query evidence

Recorded 2026-11-30. Read-only queries against IBM Context Studio context `ctx_4c451098f9e1` using the hybrid query tool. The results are retrieval evidence, not independent compliance validation. Indexed customer and case data are synthetic; briefing and project source documents remain subject to the repository's source-precedence rules.

### 1. Business rules

- Query: What documented complaint handling, redress thresholds, statutory response times and mandatory human review rules apply in the briefing or synthetic knowledge sources? Return citations and distinguish confirmed source text from demo assumptions.
- Result: no API error; 10 semantic/vector source hits, graph traversal 19 nodes / 23 relationships; warnings: 0.
- Top source citations:
  - README.md — Untitled Section (Part 2/7) (chunk dce2641a-ad58-593a-abad-f47e8ff348af)
  - resolutions.csv — CSV Header / Schema Definition (Part 1/61) (chunk 22508c32-7b9f-59f0-b6a7-f9c242193039)
  - data_dictionary.csv — complaints.csv (Part 2/14) (chunk 5caf4228-380a-56ea-8f76-cd242e3df282)
  - FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf — Step 1 of 4: Context Studio – Domain Knowledge Grounding (Part 3/36) (chunk f289c9ce-03f9-5698-b5cd-bf952965163e)
  - complaints.csv — Dataset header and schema (Part 98/101) (chunk a862b226-e934-5a16-af28-6e2904ff8abb)

### 2. Architecture

- Query: What is the Clearview demo architecture, agent sequence, handoff responsibility and named MCP tool interface documented in the project sources? Return citations and avoid adding agents.
- Result: no API error; 10 semantic/vector source hits, graph traversal 23 nodes / 22 relationships; warnings: 0.
- Top source citations:
  - FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf — Capstone Mandate (Part 4/4) (chunk 3e74b8f5-ec95-584a-9540-34c0563701df)
  - FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf — Capstone Mandate (Part 2/4) (chunk 014332b2-fb58-5d81-bf3c-d40d02cf0c3f)
  - README.md — Untitled Section (Part 7/7) (chunk effd7c59-fdc8-57be-bebd-f02bd5fc66ab)
  - FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf — Step 1 of 4: Context Studio – Domain Knowledge Grounding (Part 18/36) (chunk dd309327-9cd3-5d4b-b893-a23671705132)
  - FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf — Capstone Mandate (Part 1/4) (chunk 04d132a6-b2bc-5e2b-bda5-19901da19af0)

### 3. Synthetic edge cases

- Query: What are the source and policy details available for the synthetic vulnerable-customer, evidence-gap, ambiguous-policy, and redress-boundary scenarios? Cite source records and mark any missing/ambiguous information.
- Result: no API error; 10 semantic/vector source hits, graph traversal 16 nodes / 15 relationships; warnings: 0.
- Top source citations:
  - README.md — Untitled Section (Part 2/7) (chunk dce2641a-ad58-593a-abad-f47e8ff348af)
  - customers.csv — CSV Header / Schema Definition (Part 1/27) (chunk c90ff4a7-74a5-520c-9f62-ba13eaa26c01)
  - data_dictionary.csv — complaints.csv (Part 3/14) (chunk 6a2372ac-d76c-557c-b995-33d34d6a10e9)
  - data_dictionary.csv — complaints.csv (Part 7/14) (chunk 5e5b128b-db24-5bf8-9058-84bd4b1d2065)
  - data_dictionary.csv — complaints.csv (Part 12/14) (chunk 17100ad2-828a-5363-a248-3c05c251399f)

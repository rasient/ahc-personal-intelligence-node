# Public handoff packaging

Based on the original r3 archive, verified against its supplied SHA-256. Application and orchestrator source were retained; package description, documentation, ignore rules and CI read-only permissions were updated. Raw historical logs and screenshots were removed to reduce privacy risk. Historical reports may reference those omitted artifacts. Existing Apache-2.0 license retained. No remote repository or publication was performed.

Fresh local validation: 20 targeted Python tests and 13 subtests passed with real FastAPI 0.128.2 (memory, restore logging, r3 hardening). Full regression, live AI, Docker, browser and remote CI were not rerun for this packaging. A limited identifier and credential-pattern scan is not a comprehensive secret audit.

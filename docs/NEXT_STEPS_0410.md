# Next steps
1. Obtain SQLCipher (networked env), implement adapter+migration+rotation+backup integration, test fail-closed.
2. OS keystore adapters per platform, physically validated.
3. Run real FastAPI + CI matrix + Docker build; generate hashed lockfile (`pip-compile --generate-hashes`) and `pip audit`.
4. Persistent (non-extractable, stored) client key; secure-erase-aware temp handling; larger private backups streaming.
5. Load/DoS tests, branch coverage, a real mutation tool run.

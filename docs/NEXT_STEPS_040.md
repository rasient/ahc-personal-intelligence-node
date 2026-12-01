# Suggested next steps (after 0.4.0)

Ordered by value / risk. Items marked **L3** need an explicit human decision.

1. **Run the suite with the real FastAPI stack** on a networked machine (`pip install -e ".[dev]" && pytest`) and compare with the shim results; fix any difference (the shim cannot prove FastAPI-specific behaviour such as validation-vs-auth ordering).
2. **Build and run the Docker image** on a machine with a daemon; decide how a containerised node should be reached (bind inside the container + explicit loopback publish `-p 127.0.0.1:8765:8765`) – **L3** because it changes the network exposure model. Add a `HEALTHCHECK`.
3. **Sync tasks/projects/decisions** through the existing signed+encrypted packet format (new record kinds, conflict policy, replay rules). Today only memories travel.
4. **Real second-device test** of the sync flow on two machines (the TLS receiver has only been tested on loopback/private IP simulations).
5. **Hardware / OS key store** for the vault key (DPAPI, Keychain, libsecret, Android Keystore) and **encrypted database at rest** (SQLCipher or per-field envelope) – **L3** (new dependency, key custody).
6. **Atomic DB+anchor restore** (single directory swap or journaled two-phase) and a crash-injection test.
7. Semantic contradiction detection with local embeddings (reuse `conversation.embed`) + review UI for "supersedes".
8. Server-side filtering/pagination for lists and dashboard counters; per-actor rate limits.
9. Native mobile client against the same `/v1` contract; remote access design (mTLS or tunnelled) – **L3**.
10. Independent accessibility audit (screen reader on real devices) and Firefox/Safari/Windows browser runs.
11. Optional external models (OpenAI/DeepSeek) inside workflows only with per-request human consent, per-record redaction and spend caps – **L3**; currently impossible by construction.

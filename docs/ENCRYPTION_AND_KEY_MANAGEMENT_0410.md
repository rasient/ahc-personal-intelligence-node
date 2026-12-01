# Encryption and key management (0.4.10) – honest status
- **Whole-DB encryption: NOT implemented.** `sqlcipher3`/`pysqlcipher3`/libsqlcipher are unavailable and cannot be installed offline. No custom crypto was written. `AHC_STORAGE_MODE` other than `sqlite` fails closed (`storage.py`); this is a policy gate, not encryption.
- Field-level: sensitive memory content is encrypted with the vault master key (AES-GCM). Titles, ids, timestamps, metadata are plaintext in the DB file.
- Vault key protection: passphrase wrap (scrypt + AES-256-GCM) via `vault-protect`/`vault-status`; no silent downgrade; keys never logged.
- Private backups: `AHCENC1` envelope (scrypt N=2^17 + AEAD), 32 MiB cap. Plaintext temp files exist transiently; no secure-erase claim.
- OS/hardware keystores (DPAPI, Keychain, Secret Service, TPM, Android/iOS): **not implemented**.
- Recommendation: encrypt the volume (LUKS/BitLocker/FileVault) until SQLCipher integration is validated.

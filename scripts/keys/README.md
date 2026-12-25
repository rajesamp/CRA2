# Red Hat image verification keys

These are public keys. The [Project Hummingbird verification instructions](https://hummingbird-project.io/docs/using/verifying-images/) document both sources. Recheck the upstream fingerprints and the verifier pins together on rotation.

* [Red Hat release key 3](https://security.access.redhat.com/data/63405576.txt) is stored verbatim in `redhat-release3.pub`, including its descriptive header. Its SHA-256 fingerprint over the DER SubjectPublicKeyInfo is `ba9d26350d78893a20f337e2153a113108bfcf064085afaee60d446e63405576`.
* `redhat-rekor.pem` contains the public PEM block from `/etc/pki/sigstore/REKOR-signing-key` in the Red Hat release package of the [public UBI 10 amd64 image](https://registry.access.redhat.com/v2/ubi10/ubi/manifests/sha256:4899a49568276cc5dfbf1e5baf0dab25668c9cedf8b4944963e1a872c8c8a02b). The [layer](https://registry.access.redhat.com/v2/ubi10/ubi/blobs/sha256:78b638e118ab29720b6d18a52b1858e0e69ddb55dec6a40fc3dae8a19a205a0b) has SHA-256 `78b638e118ab29720b6d18a52b1858e0e69ddb55dec6a40fc3dae8a19a205a0b`. Its key fingerprint over DER SubjectPublicKeyInfo is the Red Hat Rekor log ID `ca942090268a346a8664aa2963df280e7e01d7e3229aa8d523c8eeebb47a0e3b`.

Cosign verifies the per-tag image signatures and their embedded Rekor signed entry timestamps offline against these keys. Fetching the published signatures requires read access to the public registry. Red Hat operates this log privately. This check authenticates the signed entry timestamps and makes no claim to an independent online Merkle inclusion audit.

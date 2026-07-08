# Observability and traces

An episode package contains `episode.json`, bounded `events.jsonl`, deterministic command logs, artifact hashes, intervention events, and optional sanitized tool/model traces.

Normalize volatile timestamps, temporary paths, random ports, and memory addresses before hashing failure fingerprints.

Do not persist access tokens, full environment dumps, raw sensitive data, unrestricted chain-of-thought, or third-party data beyond its retention policy. Missing evidence is reported as unknown, not success.

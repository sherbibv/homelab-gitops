# TVHeadend access control

TVHeadend access rules depend on the source address it sees. A proxy or NAT can change that address; verify the server-side peer rather than assuming forwarded headers are trusted.

- Limit administrative access to trusted management clients.
- Give streaming accounts only the rights they need.
- Test access from permitted and denied paths after an approved ACL change.
- Do not store real network ranges, hostnames, account inventories, credential-storage details, or probe results in this repository.

Environment-specific findings belong in a restricted operations record. Do not change production access rules without approval and a rollback plan.

# Security and privacy

| Risk | Measure |
| --- | --- |
| Stolen passwords | Argon2id hashes, 12 characters or more, lockout after 5 failures, rate limits |
| Stolen sessions | 15 minute access token kept in memory; refresh token in an HttpOnly, SameSite=Strict cookie, replaced on every use. Using an old one ends the session |
| Access to other people's data | Every query for an owner is limited to that owner. Other records answer "not found" |
| Fining the wrong person | No fine without an officer; unclear plates need confirmation; only verified owners can be fined |
| Abuse by staff | Administrators cannot issue fines; an officer cannot decide an appeal against their own approval |
| Changed evidence | AES-256-GCM encryption and a SHA-256 hash, checked on every view |
| Changed history | Each audit entry contains the hash of the one before it. The audit page can check the whole chain |
| Faked payments | Only messages with a valid, recent HMAC signature count, and the amount has to match |
| Harmful uploads | Access check before the file is read, size limit while receiving, content check, random file names |
| Exposed people | Owners get a picture with other vehicles blurred, not the full frame or the clip |
| Data kept too long | The uploaded video is deleted after processing; evidence is deleted after the retention period unless a fine is open |

## Known limits

- The audit chain shows that something was changed. Someone with full database access could rebuild the whole chain, so copy the latest hash to another system regularly.
- Rate limits are counted per API process. The account lockout is shared through the database.
- `EVIDENCE_KEY` lives in the environment. A real installation should use a key management service. Losing the key makes the evidence unreadable.
- Blurring in the owner's picture covers tracked vehicles. A pedestrian or an undetected vehicle can still be visible.
- Ownership of a vehicle is confirmed by an officer by hand, because there is no connection to the official registry.

## Before going online

- Put a TLS proxy in front and set `ENVIRONMENT=production`, `ALLOWED_HOSTS` and `CORS_ORIGINS`.
- Set `MOCK_GATEWAY_ENABLED=false` when a real payment provider is connected.
- Check the duties under the Personal Data Protection Act No. 9 of 2022 and its amendments.

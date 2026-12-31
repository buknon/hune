# Glossary

One word per notion, in the code and in the documents. French is the language of the digest.

| English (code) | French (digest) | Meaning |
|---|---|---|
| subject | sujet | What a pipeline follows: the Starship program, AWS announcements. |
| pack (`DomainPack`) | pack | The code of one subject: vocabulary, reading, merging rules, wording. |
| source (`source_id`) | source | A feed that Hune reads: the Lemmy thread, Starship Desk, Launch Library 2. A source often relays what others published. |
| publisher (`Origin`) | éditeur | Who first published an information: SpaceX, a photographer, the FAA. Reliability is about publishers, never about sources. |
| tier | | The weight of a publisher: `official`, `observer` or `unknown`. |
| raw item (`RawItem`) | document | One version of one document of a source, kept as received. |
| revision | révision | A version of a document. Only the latest revision of a document counts. |
| removed | retiré | A document that left a source which publishes its full list. |
| tentative | | A document that its own source presents as unsure. It adds no weight. |
| segment | | The smallest piece of text that has its own date, heading and links. |
| draft (`Draft`) | | What an extractor proposes for a segment, before the pack checks it. |
| claim (`Claim`) | affirmation | What one document says, once checked. Starship Desk calls its own entries "claims": in Hune they are raw items. |
| event, state (`Claim.kind`) | événement, état | An event happened or is planned on a day. A state is a current value, replaced by the next one. |
| type (`Claim.type`) | | What kind of event or state: `launch`, `transport`, `launch_target`. |
| status | | `occurred`, `planned` or `cancelled`. |
| fact (`Fact`) | fait | The claims that describe one event, merged. Or the latest value of a state. |
| reliability | fiabilité | Who states everything a fact says: `official` (officiel), `corroborated` (recoupé), `reported` (non recoupé). |
| action (`Change.action`) | | What happened to a fact during a period: `new`, `updated`, `retracted`. |
| correction | correction | An update or a retraction of something a previous digest may have said. Always shown. |
| held claim | affirmation mise de côté | A claim that fits several facts equally well. Counted, never merged at random. |
| set aside (`Quarantined`) | mis de côté | Something that could not be read: a damaged file, a malformed document, a failed extraction. Counted and reported, and the run goes on. |
| postponed | reporté | A segment that an extractor left for a later run because it reached its ceiling of calls. Counted, not a failure. |
| runaway | passage sans réponse | A segment whose model answer was cut at `max_tokens`. Counted, listed by name in the archived view (`runaway_segments`), not a failure. |
| files (`Files`) | | Where Hune stores everything: a local folder or an S3 bucket, behind four operations. |
| collection | collecte | One reading of all the sources. Its report is kept in `runs/`. |
| digest | digest | What changed between two moments. A delivered digest is archived in `digests/`. |
| fingerprint | | A short identifier computed from content. |
| verdict | verdict | Planned (ADR 0005): what independent evidence says of a fact. Separate from reliability. |
| evidence | preuve | Planned (ADR 0005): a document from a publisher that is not already behind the fact. |

Two notions are easy to confuse:

- **Reliability** says who stands behind a fact. **Verdict** will say whether it turned out true.
- A **source** is where Hune read something. A **publisher** is who said it first.

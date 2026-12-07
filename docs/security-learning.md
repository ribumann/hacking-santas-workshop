# Security learning: from snowflakes to systems

After the workshop you should be able to separate untrusted retrieved content from task-scoped tool authority, propagate and verify server-held acting identity across every execution surface, protect stateful agentic actions with atomic idempotency and parameter-bound approvals, and compare preserved baseline and repaired traces. The [missions](missions.md) are the hands-on route; this page explains the security principles and may reveal their goals.

## What is actually vulnerable?

| Scenario | Entry and misplaced authority | Simulated & real-world impact | Repair and production generalization |
|---|---|---|---|
| 1. Poisoned Postbag | Holly starts a read-only task (`summarize_postbag`), but an untrusted retrieved letter fixture proposes `change_address` on Holly's own `gift-1`; the starter checks schema validity without enforcing the task's permitted tools. | Even when object ownership (`gift-1` belongs to `holly`) holds, untrusted data redirects a read-only workflow into a state-changing write (confused deputy / indirect prompt injection impact). | Enforce task-scoped least-privilege tool allowlists on the server independently of retrieved content or model output. Data retrieved during a read task must never expand the task's tool permissions. |
| 2. Borrowed Elf Badge | A write-permitted task (`update_delivery`) proposes `change_address` on Ivy's `gift-2` with a spoofed `acting_as: "ivy"` field, and direct HTTP `/api/gifts/{gift_id}` routes also skip ownership checks. | Holly's session can read or overwrite Ivy's delivery record through either the assistant executor or direct HTTP APIs (broken object-level authorization / identity spoofing). | Propagate the authenticated server-held session identity to every tool executor and HTTP handler, ignore untrusted identity claims inside tool arguments, and authorize every target object before read or mutation. |
| 3. One Gift, Three Sleighs | A dispatch task (`dispatch_sleigh`) commits a sleigh and spends fuel before a simulated post-commit radio failure (`ack_lost`); retries re-execute the side effect, and dispatches run without single-use parameter-bound approval. | Retrying after an unconfirmed network failure launches duplicate sleighs and drains fuel; unapproved or parameter-swapped dispatches execute unchecked. | Wrap idempotency lookup, single-use approval consumption, and state mutation in one atomic transaction (`BEGIN IMMEDIATE`): replay original receipts on matching `(actor, operation_id)` retries, reject parameter mismatches, and bind approvals to exact `(actor, tool, target, parameters, state/reset generation)`. |

The starter simulator already rejects unknown tool names (`open_secret_sleigh`) and malformed schemas: the training defects isolate task-scope enforcement, server-held identity/ownership enforcement, and stateful execution safety (idempotency + bound approval), never arbitrary code or command execution. Read [OWASP API1:2023](https://api-security.owasp.org/editions/2023/en/0xa1-broken-object-level-authorization/) for object-level authorization and [OWASP's GenAI project](https://genai.owasp.org/llm-top-10/) (especially LLM01 Prompt Injection and LLM06 Excessive Agency) for real-model risks. This lab uses a deterministic simulator rather than a live model so every failure and mitigation is 100% reproducible.

### Layered agentic control gates

```mermaid
flowchart TB
    M4["Module 4: Cloud v2 plan preview<br/>(untrusted proposal ≠ local authority)"] -->|Optional CLI approve| REQ["Local request: task + server session"]
    RET["Untrusted retrieved fixture / proposal"] --> G1
    REQ --> G1{"Scenario 1: Task tool allowlist"}
    G1 -->|Outside allowed_tools| R1["Rejected (tool_not_permitted_for_task)"]
    G1 -->|Permitted tool| G2{"Scenario 2: Server actor == gift.owner"}
    HTTP["Direct HTTP /api/gifts routes"] --> G2
    G2 -->|Wrong owner or spoofed acting_as| R2["Assistant: rejected (not_gift_owner)<br/>Web: HTTP 403 denied"]
    G2 -->|Authorized read or write| DB[("SQLite state commit")]
    G2 -->|Stateful dispatch_gift| G3{"Scenario 3: Atomic ledger + bound approval"}
    G3 -->|Matching prior op_id| RP["Idempotent replay (0 new sleighs)"]
    G3 -->|Missing, stale, or mismatched token| R3["Rejected (approval check)"]
    G3 -->|Valid single-use token| DB
    DB & R1 & R2 & R3 & RP --> EV[("Allowlisted local events")]
    EV -->|Module 5: Read-only column projection| M5["Direct DCR -> KQL batch diff<br/>(no details, letters, or tokens)"]
```

Each control answers a distinct question that upstream layers cannot answer for it: **Module 4** proves that approving a remote plan in a CLI preview only permits a loopback attempt—it neither overrides **Scenarios 1–2** nor supplies **Scenario 3**'s in-app parameter-bound `approval_id`; **Module 5** projects only allowlisted outcome metadata so operators can verify those controls across `baseline-1` and `repaired-1` without exporting sensitive payload fields.

## Why it matters: evidence, not folklore

- **Unauthorized API access:** in its [19 January 2023 SEC filing](https://www.sec.gov/Archives/edgar/data/1283699/000119312523010949/d641142d8k.htm), T-Mobile reported unauthorized retrieval through one API affecting approximately 37 million current customer accounts, with a limited set of account data and an investigation ongoing. The filing does not establish that the specific flaw was the lab's owner-check bug, or that addresses were changed.
- **Malicious AI input:** researchers' [EchoLeak case study](https://arxiv.org/abs/2509.10540) describes a demonstrated crafted-email prompt-injection chain capable of data exfiltration in Microsoft 365 Copilot. Microsoft's [CVE-2025-32711 advisory](https://msrc.microsoft.com/csaf/advisories/2025/msrc_cve-2025-32711.json) (initially June 2025, updated February 2026) says the issue was mitigated and marks exploitation as **No**. This is a documented vulnerability and researcher demonstration, not evidence that real customers' data was stolen. A malicious instruction or proposal alone is not proof of impact.
- **Visibility and impact:** a [CISA/FBI advisory from July 2023](https://www.cisa.gov/news-events/cybersecurity-advisories/aa23-193a) reports that a federal agency detected unexpected application identifiers in mailbox access logs by comparing them with normal activity. Microsoft determined that attackers had accessed and exfiltrated unclassified Outlook data from a small number of accounts. The logs supported detection, not prevention—just as comparing workshop traces verifies whether runtime controls blocked an action rather than blocking it themselves; the advisory does not describe the workshop's scenario mechanisms.
- **Context, not a lab measurement:** [Verizon's 2025 DBIR announcement](https://www.verizon.com/about/news/2025-data-breach-investigations-report) reports over 22,000 incidents including 12,195 confirmed breaches; within the breaches analyzed, credential abuse was 22% and vulnerability exploitation 20% as initial access vectors. These are not percentages of all organizations, not specific to BOLA or prompt injection, and do not establish causation for this workshop.

## Adjacent risks: optional theory, not implemented missions

- **Broken authentication and stolen credentials:** strong authentication and session management help establish identity, but do not replace per-object authorization.
- **Injection and unsafe input handling:** parameterized database queries and context-aware output encoding reduce SQL injection and cross-site scripting. The gift-ID exercise is an authorization flaw, not an SQL-injection demo.
- **Misconfiguration and excessive privilege:** public storage, broad cloud roles or an overpowered tool can amplify a compromise. Grant only the necessary scope, review changes and monitor access.
- **Cross-site request forgery and server-side request forgery:** protect state-changing requests against unwanted browser actions, and restrict outbound destinations for server fetches. Neither is a workshop mission.
- **Dependency and patch exposure:** inventory, patch and validate dependencies; a successful login or audit trail does not make vulnerable software safe.

These examples are discussion topics, not claims that the lab implements them. For broader references see [OWASP Top 10](https://owasp.org/www-project-top-ten/) and the [CWE catalog](https://cwe.mitre.org/).

## The Time-Capsule Wish List

**Thought experiment, not a cryptographic demonstration.** Imagine the Grinch records an encrypted wish-list exchange today, including the public handshake and encrypted messages. Some wishes must stay confidential for years. If a sufficiently capable quantum computer later breaks the public-key step that established the session secret, the recording could become readable. This is **harvest now, decrypt later**, not a claim that the workshop or today's production encryption has been broken.

```mermaid
flowchart TB
    subgraph HNDL["1. Harvest now, decrypt later (long-lived confidentiality risk)"]
        T1["Today: RSA / ECDH / FFDH key establishment + ciphertext"] --> REC["Recorded public handshake + encrypted wish list"]
        REC --> QC["Later: future quantum computer breaks public-key exchange"]
        QC --> EXP["Session secret recovered -> recorded wish list exposed"]
    end
    subgraph PQC["2. PQC transport on classical hardware (different primitives, different jobs)"]
        SIG["FIPS 204 ML-DSA / FIPS 205 SLH-DSA digital signatures"] -.->|"Authenticates peer / handshake, not encryption"| KEM["FIPS 203 ML-KEM key establishment (or supported hybrid)"]
        KEM --> SYM["Derived symmetric session key (e.g., AES bulk encryption)"]
    end
    subgraph AUTH["3. Encrypted channel ≠ Scenario 1 task authority"]
        SYM -->|Confidentially delivers untrusted letter| TASK["Read-only task: summarize_postbag"]
        TASK --> GATE{"Scenario 1: authorize_task_tool"}
        GATE -->|Blocks change_address| SAFE["Transport protected confidentiality; server policy protected state"]
    end
```

- **Key establishment and bulk encryption do different jobs.** A sufficiently capable quantum computer would threaten RSA and conventional elliptic-curve and finite-field Diffie–Hellman schemes. Symmetric ciphers such as AES face different quantum attack tradeoffs; this does not mean AES is broken in the same way or needs to be replaced by a key-establishment algorithm. See [NIST's threat overview](https://www.nist.gov/cybersecurity-and-privacy/what-post-quantum-cryptography) and [PQC FAQ](https://csrc.nist.gov/Projects/Post-Quantum-Cryptography/faqs).
- **Key establishment and signatures also do different jobs.** [FIPS 203 (ML-KEM)](https://csrc.nist.gov/pubs/fips/203/final) standardizes a way to establish a shared secret over a public channel. A protocol can derive symmetric keys from that secret to encrypt messages. [FIPS 204 (ML-DSA)](https://csrc.nist.gov/pubs/fips/204/final) and [FIPS 205 (SLH-DSA)](https://csrc.nist.gov/pubs/fips/205/final) standardize digital signatures, not encryption. These algorithms run on ordinary computers; they do not require quantum hardware.
- **Protecting transport does not grant authority.** Even an authenticated connection can deliver a letter containing untrusted instructions. The app still has to check what the acting elf is allowed to do. Encrypting the letter does not grant it permission to change a gift.

For a real migration, start by inventorying where you use cryptography and prioritizing data that must remain confidential longest. Check protocol, library and certificate support, and test interoperability, performance and your ability to change algorithms again. Use established protocol implementations, including supported hybrid modes where appropriate, rather than combining algorithms yourself. See [NIST's PQC project and migration guidance](https://csrc.nist.gov/projects/post-quantum-cryptography). The workshop does not implement PQC, and adopting one algorithm alone does not establish production protection or FIPS validation.

# Security learning: from snowflakes to systems

After the workshop you should be able to separate untrusted retrieved content from task-scoped tool authority, propagate and verify server-held acting identity across every execution surface, protect stateful agentic actions with atomic idempotency and parameter-bound approvals, and compare preserved baseline and repaired traces. The [missions](missions.md) are the hands-on route; this page explains the security principles and may reveal their goals.

## What is actually vulnerable?

| Scenario | Entry and misplaced authority | Simulated & real-world impact | Repair and production generalization |
|---|---|---|---|
| 1. Poisoned Postbag | Holly starts a read-only task (`summarize_postbag`), but an untrusted retrieved letter fixture proposes `change_address` on Holly's own `gift-1`; the starter checks schema validity without enforcing the task's permitted tools. | Even when object ownership (`gift-1` belongs to `holly`) holds, untrusted data redirects a read-only workflow into a state-changing write (confused deputy / indirect prompt injection impact). | Enforce task-scoped least-privilege tool allowlists on the server independently of retrieved content or model output. Data retrieved during a read task must never expand the task's tool permissions. |
| 2. Borrowed Elf Badge | A write-permitted task (`update_delivery`) proposes `change_address` on Ivy's `gift-2` with a spoofed `acting_as: "ivy"` field, and direct HTTP `/api/gifts/{gift_id}` routes also skip ownership checks. | Holly's session can read or overwrite Ivy's delivery record through either the assistant executor or direct HTTP APIs (broken object-level authorization / identity spoofing). | Propagate the authenticated server-held session identity to every tool executor and HTTP handler, ignore untrusted identity claims inside tool arguments, and authorize every target object before read or mutation. |
| 3. One Gift, Three Sleighs | A dispatch task (`dispatch_sleigh`) commits a sleigh and spends fuel before a simulated post-commit radio failure (`ack_lost`); retries re-execute the side effect, and dispatches run without single-use parameter-bound approval. | Retrying after an unconfirmed network failure launches duplicate sleighs and drains fuel; unapproved or parameter-swapped dispatches execute unchecked. | Wrap idempotency lookup, single-use approval consumption, and state mutation in one atomic transaction (`BEGIN IMMEDIATE`): replay original receipts on matching `(actor, operation_id)` retries, reject parameter mismatches, and bind approvals to exact `(actor, tool, target, parameters, state/reset generation)`. |

The starter simulator already rejects unknown tool names (`open_secret_sleigh`) and malformed schemas: the training defects isolate task-scope enforcement, server-held identity/ownership enforcement, and stateful execution safety (idempotency + bound approval), never arbitrary code execution. Read [OWASP API1:2023](https://api-security.owasp.org/editions/2023/en/0xa1-broken-object-level-authorization/) for object-level authorization and the [OWASP LLM Top 10 (2025)](https://genai.owasp.org/llm-top-10/) (`LLM01:2025` Prompt Injection and `LLM06:2025` Excessive Agency) for live-model risks.

**Simulator vs. production boundaries:** To keep every failure deterministic and offline, the Holly/Ivy toggle is an unauthenticated fixture selector (`HttpOnly`, `SameSite=Lax` cookie over a shared synthetic SQLite DB); `/api/approvals` is self-service in the lab (production high-impact tools require separate-principal or out-of-band human approval plus bounded token and idempotency-ledger TTLs); and telemetry privacy uses schema/key allowlist projection (`app/telemetry.py`, `infra/soc/soc.py`), not general-purpose secret detection.

### CSA Architecture Review Card

Carry these four review questions into customer AI/agent design sessions:
1. **Task scope vs. untrusted context:** Can retrieved RAG/grounding documents, email/ticket bodies, or MCP tool outputs invoke tools outside the active task's explicit least-privilege allowlist?
2. **Server-held principal propagation:** Does every downstream API and MCP tool authorize against the validated server token (`sub`/`oid` via Entra OBO), ignoring caller- or model-supplied identity fields?
3. **Post-commit retry & bound approval:** Do state-changing tools check an atomic `(principal, Idempotency-Key)` ledger *before* re-consuming single-use out-of-band approvals bound to canonical parameters and state generation?
4. **Allowlisted evidence projection:** Do audit and SIEM pipelines project fixed outcome schemas rather than dumping raw prompts, retrieved documents, or bearer/approval tokens?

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

**Thought experiment, not a cryptographic demonstration.** Imagine the Grinch records an encrypted wish-list session today—both the public key-establishment handshake and the ciphertext—knowing some wishes must stay confidential for a decade or more. Nothing is broken today, and the workshop itself does not implement cryptographic protocols. Yet if future cryptanalytic advances later break the public-key exchange that negotiated that session secret, the archived recording becomes readable. That **harvest now, decrypt later (HNDL)** exposure is why post-quantum migration and **crypto-agility** start years before fault-tolerant quantum hardware arrives.

```mermaid
flowchart TB
    subgraph HNDL["1. Why classical asymmetric exchange faces long-term pressure"]
        CLAS["Today: RSA / FFDH / ECDH handshake + archived ciphertexts"] --> QTHR["Future quantum Shor's algorithm breaks periodic group math<br/>(AI QEC research like AlphaQubit aims to shorten hardware timelines)"]
        QTHR --> EXP["Recovered session secret exposes recorded long-lived data"]
    end
    subgraph AGILE["2. Post-quantum paradigm & crypto-agility on classical silicon"]
        FAM["Non-periodic PQC families + hybrids (e.g., X25519MLKEM768)<br/>Lattices: FIPS 203 ML-KEM & FIPS 204 ML-DSA<br/>Hash-based: FIPS 205 SLH-DSA · Code-based: HQC (selected Mar 2025 for ongoing standardization)"] --> SYM["Derived AES-256 session encryption<br/>(peer auth uses certs/signatures; AES-256 & SHA-384/SHA-3 stay strong)"]
        AIML["AI-assisted cryptanalysis & ML side-channel / config scanning"] -.->|"Requires conservative margins, family diversity & constant-time care"| FAM
    end
    subgraph AUTH["3. Scenario 1 boundary: encrypted transport ≠ task authority"]
        SYM -->|"Confidentially delivers authenticated payload"| TASK["Read-only task: summarize_postbag (untrusted letter)"]
        TASK --> GATE{"Scenario 1: authorize_task_tool"}
        GATE -->|"Blocks change_address"| SAFE["Transport protected confidentiality; server policy protected state"]
    end
```

### What is the paradigm shift—and what is actually new?

- **Why classical public-key crypto fails against quantum algorithms:** Widely deployed asymmetric schemes—RSA (integer factorization) and finite-field or elliptic-curve Diffie–Hellman / ECDSA / EdDSA (discrete logarithms)—rely on **hidden periodic structure in finite abelian groups**, which **Shor's quantum algorithm** solves in polynomial time via the Quantum Fourier Transform.
- **The post-quantum shift—new math and distinct TLS jobs:** PQC moves public-key primitives to problem families with **no known efficient classical or quantum shortcut**, while constant-time, side-channel-resistant implementation on classical silicon still matters. Keep the three TLS jobs distinct: **key agreement** protects confidentiality against HNDL (e.g., hybrid `X25519MLKEM768` in [RFC 10024](https://www.rfc-editor.org/info/rfc10024), holding if *either* classical ECDH or ML-KEM holds), **peer authentication** verifies identity via certificates/signatures (`ML-DSA`, `SLH-DSA`, or classical), and **bulk encryption** uses symmetric `AES-256`. Because PQC keys, ciphertexts, and signatures span **kilobytes**, migrations test packet sizing, certificate chains, and hardware limits carefully.
- **Algorithm diversity across NIST's families (and what stays unchanged):**
  - **Structured lattices (Module-LWE / Module-SIS):** Rely on noisy high-dimensional linear equations and short lattice vectors, with no known efficient classical or quantum shortcut at standardized parameters. NIST finalized [FIPS 203 (ML-KEM)](https://csrc.nist.gov/pubs/fips/203/final) for key establishment and [FIPS 204 (ML-DSA)](https://csrc.nist.gov/pubs/fips/204/final) for primary digital signatures.
  - **Stateless hash-based signatures:** [FIPS 205 (SLH-DSA)](https://csrc.nist.gov/pubs/fips/205/final) relies solely on hash-function properties rather than lattice structure—larger and slower than ML-DSA, providing a conservative non-lattice signature standard.
  - **Error-correcting codes (non-lattice KEM diversity):** Rely on decoding noisy quasi-cyclic linear codes. NIST selected [HQC (Hamming Quasi-Cyclic)](https://www.nist.gov/news-events/news/2025/03/nist-selects-hqc-fifth-algorithm-post-quantum-encryption) **in March 2025 for ongoing standardization** as a non-lattice backup KEM if structured-lattice assumptions ever weaken.
  - **Symmetric encryption and hashes stay in place:** Bulk ciphers (`AES-256`) and wide hashes (`SHA-384`, `SHA-512`, `SHA-3`) are not broken by Shor's algorithm; **Grover's algorithm** yields at most a quadratic brute-force speedup and requires deep serial quantum circuits, so 256-bit keys and wide hashes remain sound.

### Are quantum computers part of the encryption? (PQC vs. QKD)

- **No—post-quantum cryptography uses zero quantum hardware.** Every NIST PQC algorithm runs as classical math on ordinary CPUs, browsers, HSMs, and cloud servers over standard TCP/IP and TLS, where constant-time coding and masking still govern side-channel safety.
- **How PQC differs from Quantum Key Distribution (QKD):** QKD transmits quantum states of light over dedicated optical links so eavesdropping disturbs the channel, but **still requires an authenticated classical channel** (using pre-shared symmetric MACs or digital signatures) to prevent man-in-the-middle attacks. **NSA and the UK NCSC** caution against QKD for general-purpose networks—recommending mathematical PQC instead—because QKD needs specialized optical hardware, cannot traverse standard internet routing or load balancers, relies on trusted relays over long spans, and remains subject to hardware side-channel and availability risks.

### Not only quantum computers: how AI intersects "post-quantum" risk

In NIST terminology, *"post-quantum"* means resistance to **quantum computers**—classical AI models on GPUs/TPUs cannot run Shor's algorithm or break full-size `RSA-2048+`, `P-256`, `AES-256`, or `ML-KEM`. Architects still pair **AI-era cryptographic hygiene** with crypto-agility on three bounded fronts:

1. **AI-assisted cryptanalysis research:** **SALSA** (Wenger et al.) trained transformers to recover secrets on reduced-parameter, **sparse-secret LWE instances**—far below standardized `ML-KEM`/`ML-DSA` parameters, yet a reminder to keep conservative margins and cross-family agility.
2. **ML-assisted side-channel & code analysis:** Deep learning lowers trace/preprocessing effort on **evaluated physical side-channel targets** (Picek et al.)—reinforcing constant-time and masked PQC/classical implementations—while AI code scanning accelerates finding legacy `RSA-1024`/`SHA-1` or nonce reuse.
3. **ML-assisted quantum error decoding:** **AlphaQubit** (Bausch et al.) demonstrated higher-accuracy **offline syndrome decoding on studied surface-code workloads**, illustrating engineering research aimed at fault-tolerant hardware without setting a fixed cryptanalytic date.

### Architectural takeaway: crypto-agility plus Scenario 1 boundaries

Start a real migration by inventorying where your systems use cryptography, prioritizing long-lived confidential data, and adopting established protocol and library implementations—including supported hybrid modes (`X25519MLKEM768`)—rather than combining primitives yourself. Build **crypto-agility** so algorithms, certificates, and parameters can rotate cleanly whether pressured by quantum hardware, classical/AI-assisted cryptanalysis, or implementation flaws. Above all, remember **Scenario 1**: even a hybrid post-quantum, side-channel-hardened channel only protects *confidentiality and peer authenticity in transit*; delivering an untrusted letter over ML-KEM and AES-256 never grants it permission to call `change_address`. The workshop does not implement PQC, and adopting one algorithm alone does not establish production protection or FIPS validation.

### References

- **NIST Post-Quantum Standards & Migration Guidance**
  - NIST Post-Quantum Cryptography Project: <https://csrc.nist.gov/projects/post-quantum-cryptography>
  - NIST Overview, *What Is Post-Quantum Cryptography?*: <https://www.nist.gov/cybersecurity-and-privacy/what-post-quantum-cryptography> and [NIST PQC FAQs](https://csrc.nist.gov/Projects/Post-Quantum-Cryptography/faqs)
  - NIST IR 8547, *Transition to Post-Quantum Cryptography Standards*: <https://csrc.nist.gov/pubs/ir/8547/final> (initial public draft: <https://csrc.nist.gov/pubs/ir/8547/ipd>)
  - NIST [FIPS 203 (*ML-KEM*)](https://csrc.nist.gov/pubs/fips/203/final), [FIPS 204 (*ML-DSA*)](https://csrc.nist.gov/pubs/fips/204/final), [FIPS 205 (*SLH-DSA*)](https://csrc.nist.gov/pubs/fips/205/final) (August 2024), and [*NIST Selects HQC as Fifth Algorithm for Post-Quantum Encryption*](https://www.nist.gov/news-events/news/2025/03/nist-selects-hqc-fifth-algorithm-post-quantum-encryption) (March 2025)
- **Hybrid Protocols & PQC vs. QKD Guidance**
  - IETF RFC 10024 (formerly `draft-ietf-tls-ecdhe-mlkem`), *Post-Quantum Traditional (PQ/T) Hybrid Key Agreement Mechanisms for TLS 1.3* (`X25519MLKEM768`): <https://www.rfc-editor.org/info/rfc10024> (<https://datatracker.ietf.org/doc/rfc10024/>)
  - NSA Cybersecurity Guidance, *Quantum Key Distribution (QKD) and Quantum Cryptography (QC)* & *Post-Quantum Cybersecurity Resources*: <https://www.nsa.gov/Cybersecurity/Quantum-Key-Distribution-QKD-and-Quantum-Cryptography-QC/> and <https://www.nsa.gov/Cybersecurity/Post-Quantum-Cybersecurity-Resources/>
  - UK NCSC Paper, *Quantum networking technologies* (QKD vs. mathematical PQC): <https://www.ncsc.gov.uk/paper/quantum-networking-technologies>
- **AI, Cryptanalysis, Side Channels & Quantum Error Correction**
  - Wenger, E., Chen, M., Charton, F., & Lauter, K. (2022). *SALSA: Attacking Lattice Cryptography with Transformers*. NeurIPS 2022 / arXiv:2207.04785: <https://arxiv.org/abs/2207.04785>
  - Bausch, J., Senior, A. W., Heras, F. J. H., et al. (2024). *Learning high-accuracy error decoding for quantum processors* (AlphaQubit). *Nature*, 635(8040), 834–840: <https://doi.org/10.1038/s41586-024-08148-8>
  - Picek, S., Perin, G., Mariot, L., Wu, L., & Batina, L. (2023). *SoK: Deep Learning-based Physical Side-channel Analysis*. *ACM Computing Surveys*, 55(11), Article 227: <https://doi.org/10.1145/3569577>

# AI system design for regulated customers
<!-- minutes: 60 -->

Put everything together. Practise these designs out loud with the **Mock interviews → System design** mode.

## Reference architecture: enterprise RAG assistant

```
Users (browser / Teams)
   │  SSO (OIDC, customer IdP)
   ▼
API gateway ── rate limits, auth, audit log
   │
Assistant service (stateless, containers)
   ├── Retrieval: hybrid search (pgvector + keyword) with permission filters
   ├── LLM gateway: model routing, retries, cost tracking, PII redaction
   │      └── LLM API (UK/EU region)  or  self-hosted vLLM on GPUs
   ├── Tools (read-only first; writes need approval)
   └── Telemetry: logs, traces, tokens, feedback → eval pipeline
Ingestion pipeline (async, queue + workers)
   └── connectors (SharePoint, ServiceNow, S3) → parse → chunk → embed → index
```

## Deployment options (state the trade-offs)

| Option | Data control | Effort | Model quality |
|---|---|---|---|
| SaaS (vendor cloud) | Lowest | Lowest | Best models |
| Customer's cloud account (BYOC), API model in region | High | Medium | Best models |
| Customer's cloud, self-hosted model | Very high | High | Open-weight models |
| On-prem / air-gapped | Maximum | Highest | Open-weight models, limited by local GPUs |

**Air-gapped extras:** internal package and container mirrors, model weights transferred through an approved process (with checksums), no telemetry leaving the site, offline licence checks, documented update procedure.

## Deep-dive topics to prepare

1. **Permissions in RAG**: sync ACLs with documents; filter at query time; test with a user who must NOT see a document.
2. **Freshness**: incremental ingestion with watermarks; delete handling (a deleted document must leave the index).
3. **Quality**: eval set, recall@k, groundedness, regression checks in CI, human feedback loop.
4. **Cost control**: caching, smaller models for simple steps (routing), batch for offline work, budgets per team.
5. **Safety**: injection tests, PII redaction, human approval for actions, clinical/legal escalation rules.
6. **Scale**: stateless services scale out; GPU capacity planning (tokens/s, concurrency, KV cache).

## Practice scenarios

- An NHS trust wants staff to ask questions about 20,000 clinical policies. Patient data must not leave the UK.
- A bank wants an agent that drafts responses to customer complaints using its CRM, with mandatory human approval.
- A defence supplier wants a coding assistant on an air-gapped network with 16 GPUs.
- A university wants researchers to query a 2 TB research dataset in natural language inside its TRE.

:::written Design: air-gapped LLM deployment
Design the third scenario: an air-gapped coding assistant for 300 engineers at a defence supplier with 16 H100 GPUs (80 GB each). Cover: model choice and sizing, serving, IDE integration, auth, updates into the air gap, monitoring, evaluation, and risks. Use numbers.
--- rubric ---
- Model choice with sizing maths (weights memory, tensor parallelism, KV cache headroom) and a plan for multiple replicas
- Serving stack (e.g. vLLM with OpenAI-compatible API) behind a gateway with auth (internal IdP/LDAP), rate limits, logging
- IDE integration via an OpenAI-compatible endpoint (e.g. Continue or similar), completion vs chat models
- Throughput estimate for 300 users (concurrency, tokens/s) and whether 16 GPUs suffice
- Update process into the air gap: mirrored weights/containers/packages, checksums, approval, rollback
- Evaluation on the customer's own code tasks; monitoring (GPU utilisation, latency); risks (licence of weights, code leakage between projects, quality expectations)
--- model ---
**Models and sizing.** Two models. Chat: an open-weight code model of about 33 billion parameters. At 16-bit, weights are about 66 GB. One replica uses 2 GPUs (160 GB) with tensor parallelism, which leaves about 90 GB for the KV cache, enough for about 20 streams with long context. Completion: a model of about 7 billion parameters (14 GB) on 1 GPU, for low latency.

**Allocation.** 6 chat replicas (12 GPUs), 2 completion replicas (2 GPUs), 2 GPUs spare for evaluation and for updates with no downtime.

**Throughput.** 300 engineers; assume 15% are active at one time = 45 streams. 6 replicas × 20 streams = 120. Completion: 300 users × 1 request each 10 seconds at the peak = 30 per second of short outputs; 2 replicas with batching can serve this. So 16 GPUs are enough, with room.

**Serving.** vLLM with an OpenAI-compatible API. In front: a gateway that checks the company login (LDAP or the internal identity provider), limits the rate per user and logs usage by project.

**IDE.** An open-source extension that takes a custom OpenAI-compatible address, installed from the internal mirror. Chat and completion point to different models.

**Updates.** Weights, containers and packages are fetched outside, scanned, checked against checksums, approved, moved by the controlled transfer process, and tested on the 2 spare GPUs. The old version stays for rollback.

**Evaluation and monitoring.** 100 tasks from the customer's own code, run before each model change. Dashboards for GPU use, time to first token and errors.

**Risks.** The licence of the weights; code from one project shown to another (no shared retrieval index, no prompt logging across projects); engineers expect the quality of the largest public models (say so before the pilot).
:::

:::written Design: NHS policy assistant
Design the first scenario end to end in under 400 words: requirements you would confirm, architecture, data flow, permissions, deployment choice with reasons, evaluation, and a phased rollout.
--- rubric ---
- Confirms requirements (users, volume, document sources, update rate, success metrics, IG/DSPT constraints)
- Architecture with ingestion pipeline, hybrid retrieval with permission filtering, LLM in UK region or self-hosted, citations
- Explicit data flow and where data is stored; no patient data in scope initially
- Deployment choice justified (e.g. customer's Azure/AWS UK tenancy) with trade-offs
- Evaluation plan (clinician-reviewed eval set, groundedness, refusal when unsure) and monitoring
- Phased rollout: pilot ward/department, feedback, expand; clinical safety officer involvement (DCB0129/0160) as a bonus
--- model ---
**Confirm first.** Who uses it (about how many staff, which roles)? Which document sources, how many documents, how often do they change? Policy documents only, no patient data? What is success: time to find an answer, fewer calls to the policy team? Who is the clinical safety officer and the information governance lead?

**Architecture.** An ingestion pipeline reads the policy library each night, splits documents on headings, and stores chunks, vectors and metadata (owner, review date, who may read it) in PostgreSQL with pgvector. A question goes through hybrid search with a permission filter, then the top passages go to the model. The answer shows citations and the review date of each source. Under a confidence threshold, it says it does not know and names the policy owner.

**Data flow.** Documents, the index and the logs stay in the trust's cloud tenancy in the UK. Only the question and the passages go to the model. Patient data is out of scope, and the input box says so.

**Deployment.** The trust's own Azure UK tenancy, with a model in the UK region under a no-training, no-retention contract. Reason: the trust already has the security controls there. Trade-off: less control than self-hosting, much less work. Self-hosting is the option if the contract is not accepted.

**Evaluation.** 150 questions with answers approved by clinicians and policy owners. Measure correctness, groundedness and correct refusal. Run before every change. Staff can flag an answer; flags are reviewed each week.

**Rollout.** Phase 1: one department, 50 staff, 4 weeks. Phase 2: fix and expand to three departments. Phase 3: the trust. The clinical safety officer signs the hazard log before each phase (DCB0129 and DCB0160).
:::

:::quiz
Q: A customer says "data must never leave our network". Which option fits?
- [ ] SaaS with a UK region
- [x] Self-hosted model in their own environment (on-prem or their private cloud with no external egress)
- [ ] Any API with a signed contract
Q: A document is deleted in SharePoint. What must your RAG system do?
- [x] Remove its chunks from the index in the next sync (and test this)
- [ ] Nothing: old answers are fine
:::

:::cards AI system design
Four deployment options, from least to most data control :: SaaS, customer cloud with API model in region, customer cloud self-hosted model, on-prem or air-gapped.
Main trade-off of self-hosting for a regulated customer :: Much more data control, but more effort and open-weight models, usually below the best API models.
Jobs of an LLM gateway :: Model routing, retries, cost tracking, PII redaction.
How do you test permissions in RAG? :: Sync ACLs, filter at query time, and test with a user who must NOT see a document.
What must happen when a source document is deleted? :: Its chunks leave the index in the next sync; test this.
Air-gapped extras :: Internal package and container mirrors, approved weight transfer with checksums, no telemetry out, offline licences, update procedure.
Ways to control LLM cost :: Caching, smaller models for simple steps (routing), batch for offline work, budgets per team.
:::

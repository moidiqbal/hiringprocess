# Hiring automation reference review

Reviewed as design references on 2026-12-09. These repositories are prototypes or demos, not production-ready hiring systems. The implementation in this project uses their workflow ideas while keeping candidate data, recruiter decisions, provider adapters, and the audit trail in one application.

## Useful patterns

| Reference | Useful idea | What this project should retain or avoid |
| --- | --- | --- |
| [agentic-hr-assistant](https://github.com/sudarshanshinde29/agentic-hr-assistant) | Small LangGraph agents for job planning and checklists | Keep orchestration modular; its README describes calendar and ATS integration as future work. |
| [recruitment-ai-agent](https://github.com/avinash00134/recruitment-ai-agent) | FastAPI, resume parsing, candidate records, dashboard | Keep API-first document intake; avoid opaque static scores and culture-fit ranking. |
| [langchain-chatbot](https://github.com/RashmikaMadaela/langchain-chatbot) | Candidate-facing RAG/chat interaction | Useful for answering questions from approved role information; it is not an applicant tracking workflow. |
| [RAG-Agent-Resume-Analyzer](https://github.com/burakaitechnologies/RAG-Agent-Resume-Analyzer) | Resume retrieval with source-grounded answers; supports PDF/DOCX/TXT and Pinecone-backed semantic search | Useful as an optional evidence-retrieval pattern. Its current code hardcodes OpenAI/Pinecone, clears the entire configured index before re-indexing, accepts a server filesystem path from the request, has no visible authentication, and runs Flask debug mode on `0.0.0.0`. Do not reuse those deployment/indexing choices or its cultural-fit/comparative scoring prompt. Isolate retrieval by tenant, job and application, and keep evidence summaries advisory. |
| [Agentic-Resume-Ranker](https://github.com/Haider-Ali-AI/Agentic-Resume-Ranker) | Simple n8n automation demonstration | Do not adopt keyword-only ranking or automatic candidate rejection. |
| [HireMind](https://github.com/DHIWAHAR-K/HireMind) | LangGraph planning across role, interview and offer stages | Reuse explicit workflow stages; replace simulated business data with real integrations. |
| [recruitment-process-audit-agent-skill](https://github.com/dungnotnull/recruitment-process-audit-agent-skill) | Criteria, process audit, bias-review prompts | Keep an audit trail and check process consistency; an audit prompt is not legal certification. |
| [Agentic-Company-Scout](https://github.com/Kavinkarthick2005/Agentic-Company-Scout) | Research → validate → clean/retry graph pattern | Reuse validation and bounded retries for integrations; most of the repository is not ATS functionality. |
| [AI-Recruitment-Agent](https://github.com/Ancastal/AI-Recruitment-Agent) | Distinct screening, interview and data-management roles | Keep role separation, but replace hardcoded files and CSV-only state with durable records. |
| [RecruitmentAgent-AI](https://github.com/hari7261/RecruitmentAgent-AI) | FastAPI/SQLAlchemy, migrations, org-scoped applications, deterministic evidence | Strong backend structure reference; retain explainable criteria evidence and add auth/tenant boundaries before deployment. |
| [AI-Agent-for-HR-AzureOpeanAI](https://github.com/AlbertCySe/AI-Agent-for-HR-AzureOpeanAI) | Azure OpenAI integration example | Provider-specific adapter is one option; avoid brittle formatted-text parsing and opaque score decisions. |
| [agentic-hr-ai-app](https://github.com/Sahithi-Sane/agentic-hr-ai-app) | Separate job planner, resume filter, scheduler, onboarding agents | Good task decomposition and slot generation concept; its README lists Google Calendar/ATS integrations as future work. |
| [HireFazz](https://github.com/kalibani/HireFazz) | Product-shaped flow for job publishing, CV intake and one-way interviews | Useful end-to-end screen map; do not copy automatic answer scoring without transparent evidence and human review. |
| [SaaS-CV-Creation](https://github.com/miroshar-success/SaaS-CV-Creation) | Near-duplicate product structure to HireFazz | Treat as a related implementation, not an independent workflow reference. |
| [ATS_SYSTEM](https://github.com/vallirajasekar/ATS_SYSTEM) | Gemini-powered resume extraction and tracking concept | Keep parsing behind a provider boundary; the README calls it educational/experimental and describes a small Streamlit app. |
| [Advanced-HR-Assistant-using-Large-Language-Models](https://github.com/chirag1902/Advanced-HR-Assistant-using-Large-Language-Models) | Job-description help, role-based chat interview, email toolkit concept | Useful feature checklist; its described automatic scoring/shortlisting needs human-controlled decisions and reliable identity/security first. |
| [Talent-Hiring-Assistant](https://github.com/shivamj2001/Talent-Hiring-Assistant) | Lightweight Streamlit/LangChain interview assistant | Useful interaction prototype, not an end-to-end ATS. |
| [VarunKesarwani profile](https://github.com/VarunKesarwani/VarunKesarwani) | Profile describes .NET, MCP, multi-provider and local-model experience | This is a profile repository, not reusable hiring software. It supports keeping the integration boundary language-neutral. |

## Design choices for this project

- Use a durable ATS domain model for jobs, applications, candidate documents, interviews and audit events; use LangGraph for stateful workflows and deterministic code for transitions.
- Record job-related evidence and missing documents. Do not let an LLM rank, accept or reject a person; leave status decisions with the recruiter.
- Bind interview stages/questions to the published job. Candidate interview links are scoped to a single interview record.
- Treat calendar, email, storage, ATS/CRM and other systems as MCP or API tools. Discover tool schemas and map supported fields instead of assuming one provider's argument names.
- Keep model selection configurable across hosted and local providers. Business workflow must still work when no model is configured.
- Before production, add authentication and tenant isolation, encrypted/private document storage, consent/retention controls, reliable notification delivery, calendar availability and rescheduling, and provider-specific integration configuration. These are not solved merely by adding an agent framework.

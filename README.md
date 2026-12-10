# Hiring Process

An agent-assisted hiring workspace for publishing roles, collecting role-specific documents, reviewing applications, running structured candidate interviews, and coordinating calendars through MCP or HTTP integrations.

## Run locally

```sh
uv sync --extra openai
uv run uvicorn hiringprocess.main:app --reload
```

Open `http://127.0.0.1:8000`. Copy `.env.example` to `.env` and choose a model provider and MCP servers. The app starts in a useful local mode without model credentials; the published interview plan still runs with its configured questions.

## Model providers

The same LangGraph workflow can use different LangChain chat-model integrations. Install only the provider adapter you use:

| Provider | Install extra | `LLM_PROVIDER` | Configuration |
| --- | --- | --- | --- |
| OpenAI | `openai` | `openai` | `LLM_API_KEY`, `LLM_MODEL` |
| Google Gemini | `google` | `google_genai` | `LLM_API_KEY`, `LLM_MODEL` |
| Azure OpenAI | `azure` | `azure_openai` | API key, deployment in `LLM_MODEL`, Azure endpoint and API version |
| AWS Bedrock | `aws` | `bedrock_converse` | `LLM_MODEL`, `AWS_REGION`, standard AWS credential chain |
| Ollama | `ollama` | `ollama` | `LLM_MODEL`, `OLLAMA_BASE_URL` |
| Local or hosted OpenAI-compatible API | `openai` | `openai_compatible` | `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` |

For example, `uv sync --extra google` installs Gemini support. `uv sync --extra all-model-providers` installs the listed provider packages. Provider credentials are never stored in hiring records.

## Hiring workflow

1. Create a job with requirements, multiple interview stages, stage durations/questions, and required documents.
2. Publish it to create a public application link.
3. Candidates apply and upload the requested documents.
4. The screening assistant checks completeness and job-related evidence, then prepares a review for a human recruiter.
5. Recruiters choose a time and invite candidates to a structured interview derived from that job's interview plan. A configured calendar MCP tool can create the event after recruiter approval, with the candidate interview link in the event description when the tool supports it; calendar availability lookup and slot selection are not implemented yet.
6. The interview assistant asks the published stage questions in order, can ask a model-generated clarification between planned questions, records answers, and prepares a scorecard rubric for human review.
7. Recruiters make the final decision. Candidate message drafting and delivery integrations are not implemented yet.

The agent does not make hiring decisions or infer protected traits. Calendar event creation requires recruiter confirmation, and status changes are explicit recruiter actions. MCP tools are discovered from configured servers; per-tool authorization policies remain a production requirement.

## Integration model

Connectors are tool providers, not vendor-specific workflow logic. MCP servers can expose calendar availability, event creation, document storage, email, and CRM synchronization; ordinary JSON APIs can be wrapped as MCP tools. Configure Streamable HTTP servers with `MCP_SERVERS` as a JSON array, for example `[{"name":"company-tools","url":"http://localhost:9000/mcp"}]`. The app discovers tools and can book a calendar event only after recruiter confirmation. Keep connector credentials in a secret manager in production.

## Current scope

The initial app provides a single-tenant local workspace and workflow foundation. Candidate interviews use unguessable links and follow the job's published interview plan. Before production use, add organization authentication, encrypted file storage, retention controls, audit export, link expiry/revocation, and a reviewed connector authorization policy.

## Design notes from the reference repos

The implementation uses explicit LangGraph workflow state, configurable role criteria, document provenance, and human review gates. It does not copy the reference repos' fixed-provider demos or automatic candidate ranking. Candidate evidence stays traceable to published criteria; agents do not make hiring or rejection decisions. See [REFERENCE_REVIEW.md](REFERENCE_REVIEW.md) for repository-by-repository notes.

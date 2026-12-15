# DevPilot AI — Chatbot Feature Presentation

*Presentation-ready slide content. Feature availability depends on the configured deployment; this deck describes capabilities implemented in the repository, not a deployment certification.*

## Slide 1 — DevPilot AI: an engineering copilot for your codebase

- Ask questions about a repository in natural language.
- Investigate bugs, review changes, understand CI, and explore code from one engineering workspace.
- Ground responses in indexed source code and documentation, with links back to evidence.

**Speaker note:** DevPilot is designed to help developers understand and investigate software projects. It supports human decision-making; it does not silently change a repository.

## Slide 2 — Chat grounded in repository evidence

- Connect a GitHub repository and index its contents, or browse an accessible public repository.
- Ask about architecture, implementation details, tests, documentation, security-sensitive code, and build workflows.
- Receive streamed responses with source citations, file locations, snippets, and index/run context.
- Inspect retrieval results, agent/tool activity, and execution details to understand how an answer was produced.
- For general engineering questions without a selected repository, use the configured web-search path.

**Speaker note:** Repository-backed answers are intended to be traceable to indexed evidence. Always verify recommendations against the source and current repository state.

## Slide 3 — Focused engineering workflows

- **Bug investigation:** analyze a problem description or stack trace and trace likely causes through repository code.
- **Code review:** review a pull request, commit, or pasted diff and surface potential issues and test suggestions.
- **CI/CD intelligence:** inspect GitHub Actions workflows and run information, summarize failures, and highlight possible fixes.
- **Repository Q&A:** route questions to focused code-understanding and documentation workflows.
- **Security analysis:** inspect selected code and report findings from the available analysis workflows.

**Speaker note:** These features provide analysis and suggestions—not a guarantee that every defect will be found or that suggested fixes are correct. Review generated findings before acting on them.

## Slide 4 — Repository indexing and exploration

- Connect and manage repositories from the workspace.
- Track indexing progress and runs; support incremental updates and full re-indexing.
- Explore branches, files, symbols, imports, languages, entry points, dependencies, tests, and security-sensitive paths.
- Generate symbol and import/dependency relationship graphs.
- Review repository context such as contributors, open issues, pull requests, and sampled change hotspots where available.

**Speaker note:** Repository exploration depends on GitHub access, API limits, and successful retrieval of repository content. Some history and health metrics are sampled or approximate.

## Slide 5 — Document knowledge and retrieval

- Add user-managed documents and search a shared knowledge library.
- Ingest supported PDF, DOCX, Markdown, and text files, plus supported documents from URLs.
- Ask questions against the knowledge base and inspect matching passages.
- Use semantic and keyword retrieval to find both conceptually related and exact-term matches.
- Explore retrieval results and ranking details in the retrieval playground.

**Speaker note:** Knowledge-base results depend on the documents that have been ingested and the retrieval configuration. Check source passages for context and freshness.

## Slide 6 — Conversation continuity and personalization

- Search and filter conversation history; reopen, rename, pin, export, or delete conversations.
- View and remove stored memories, and save assistant preferences where enabled.
- Keep project discussions available for follow-up instead of repeating repository context.

**Speaker note:** History and memory availability is subject to account settings and deployment configuration.

## Slide 7 — Tools and integrations

- Integrate with GitHub for repository context, pull requests, issues, and CI information.
- Connect to configured Model Context Protocol (MCP) servers and inspect discovered tools.
- Run available tools and review the call log; approval controls apply to configured write-capable actions.
- Configure model/provider and GitHub settings through the platform's settings experience.

**Speaker note:** Available tools depend on server configuration and permissions. Treat external tool output as untrusted input and review any proposed action.

## Slide 8 — Usage, administration, and governance

- View recorded model/tool calls, token usage, latency, fallback activity, rate limits, and estimated costs.
- Provide admins with workspace-level usage and operational views.
- Manage users, roles, repository access, audit information, and backups through admin settings where enabled.
- Apply Viewer, Developer, and Admin access levels and repository access controls.

**Speaker note:** Usage metrics and cost estimates reflect recorded activity and configured provider pricing; they are operational indicators, not billing statements.

## Slide 9 — Designed for transparent, controlled assistance

- Keep provider credentials on the server side and enforce access checks in the backend.
- Treat repository files, documents, and CI logs as untrusted content.
- Make source evidence, retrieval, and tool activity inspectable.
- Keep ordinary chat and analysis read-oriented; review proposed changes before applying them.
- Apply explicit approval controls where write actions are configured.

**Speaker note:** Security depends on correct deployment configuration, credential management, and access policies. Consult the project's security documentation before production use.

## Slide 10 — Product surfaces and availability

- **DevPilot engineering workspace:** the primary Streamlit interface for chat, repositories, knowledge, history, tools, usage, and settings.
- **DocPilot web app:** a separate, narrower React document-Q&A experience with citations and document management; it is an optional web surface, not the same UI as the full DevPilot workspace.
- Deployment, authentication providers, integrations, and individual features vary by environment.

**Speaker note:** Verify which interface and services are enabled in the target environment before presenting a live demo. A feature in the codebase is not proof that it is deployed or operational.

## Slide 11 — Suggested demo flow

1. Open a connected repository and show its indexing status.
2. Ask a code question and follow a citation to the relevant source.
3. Run a bug-investigation or diff-review workflow and discuss the evidence and caveats.
4. Open the repository explorer or graph to show code relationships.
5. Search an ingested document and inspect the matching passage.
6. Finish with conversation history, MCP tools, or the usage dashboard, depending on deployment.

## Closing message

**DevPilot AI brings repository-grounded chat, focused engineering workflows, knowledge retrieval, and inspectable integrations together—helping teams investigate software faster while keeping developers in control.**

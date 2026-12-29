# Container network and outbound access

The `ollama_internal` Compose network is marked `internal` and is attached only to the API and Ollama services. Ollama has no published host port, so the API can reach it at `http://ollama:11434` while Ollama has no route to the Internet through this network. The API remains attached to Compose's default network to reach PostgreSQL, Redis, and the host-published web service.

This boundary does not restrict the API's own outbound traffic. The API needs outbound access for GitHub repository operations, OSV vulnerability queries, configured SMTP delivery, and any configured external AI provider. Enforce an explicit destination/port allowlist for API egress with the deployment's firewall or outbound proxy. Keep that allowlist limited to the configured providers and endpoints, and update it when integrations change.

The internal-only network is a Compose-level control; deployments that add networks, Kubernetes, or external routing must implement equivalent egress controls in their platform network policy or firewall.

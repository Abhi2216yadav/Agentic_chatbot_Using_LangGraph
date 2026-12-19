# Agentic Chatbot Using LangGraph

[![Validate, publish, and deploy](https://github.com/Abhi2216yadav/Agentic_chatbot_Using_LangGraph/actions/workflows/cicd.yml/badge.svg)](https://github.com/Abhi2216yadav/Agentic_chatbot_Using_LangGraph/actions/workflows/cicd.yml)

A full-stack Streamlit AI assistant built with LangGraph. It supports document-grounded answers, live web search, weather, stock prices, calculator operations, SQLite checkpoint persistence, per-conversation document isolation, and human-in-the-loop approval for simulated stock purchases.

## Features

- **LangGraph agent workflow** with a reasoning node and tool node
- **Human-in-the-loop purchases** that pause execution until the user approves or rejects
- **RAG over PDF and TXT uploads** with per-conversation embedding indexes
- **Conversation persistence** in SQLite, including restart-safe chat history
- **Multiple tools:** Tavily search, calculator, Alpha Vantage stock quote, OpenWeather weather, and document retrieval
- **Isolated document context:** switching chats switches or clears the active RAG index
- **Docker deployment:** non-root container, health check, persistent volumes, and GHCR publishing
- **CI/CD:** syntax and smoke tests, dependency audit, container build, vulnerability scan, and optional VPS deployment

## Technology Stack

| Layer | Technology |
|---|---|
| UI | Streamlit 1.65 |
| Agent framework | LangGraph 1.2 |
| LLM | Groq-hosted `openai/gpt-oss-120b` through LangChain OpenAI compatibility |
| Embeddings | Google Gemini Embeddings |
| Search | Tavily |
| Persistence | SQLite through `langgraph-checkpoint-sqlite` |
| Document processing | PyPDF, LangChain text splitters |
| Containerization | Docker and Docker Compose |
| Delivery | GitHub Actions and GitHub Container Registry |

## Project Structure

```text
app.py                         # Streamlit UI and session/thread orchestration
backend.py                     # LangGraph graph, tools, RAG, and SQLite checkpointing
requirements.txt               # Pinned Python dependencies
Dockerfile                     # Production container image
docker-compose.yml             # VPS container and volume configuration
.env.example                   # Required environment variables
.github/workflows/cicd.yml     # Validation, publish, scan, and deploy pipeline
tests/test_smoke.py            # Standard-library smoke tests
data/rag/<thread-id>/          # Per-conversation uploaded files and RAG index
chatbot.db                     # Runtime LangGraph checkpoints
```

## Runtime Workflow

```text
Streamlit chat input
        |
        v
Save/upload conversation data
        |
        v
LangGraph chat_node
        |
        +--> Direct answer
        |
        +--> Tool call --> ToolNode --> chat_node --> final answer
                               |
                               +--> purchase_stock --> interrupt
                                                        |
                                                        +--> Approve
                                                        +--> Reject
```

### Human-in-the-loop process

1. The user asks to purchase stock.
2. LangGraph calls `purchase_stock` and reaches the `interrupt(...)` checkpoint.
3. Streamlit reads the interrupt and shows **Approve** and **Reject**.
4. Approving resumes the graph with `yes`; rejecting resumes it with `no`.
5. The result is added to the persisted conversation and displayed in the chat.

### RAG process

1. The user attaches one or more PDF or TXT files.
2. Files are copied into `data/rag/<thread-id>/`.
3. Documents are loaded, split into overlapping chunks, and embedded.
4. Chunks and vectors are saved locally as `rag_store.json`.
5. `rag_tool` embeds the question and returns the four most similar chunks.
6. Switching conversations automatically activates only that conversation's RAG index.

## Prerequisites

- Python 3.12 recommended
- Docker and Docker Compose for container deployment
- API keys for the features you use

## Local Setup

### 1. Clone and create an environment

```powershell
git clone https://github.com/Abhi2216yadav/Agentic_chatbot_Using_LangGraph.git
cd Agentic_chatbot_Using_LangGraph
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy [.env.example](.env.example) to `.env` and replace placeholder values.

```env
GROQ_API_KEY=...
GOOGLE_API_KEY=...
TAVILY_API_KEY=...
OPENWEATHER_API_KEY=...
ALPHA_VANTAGE_API_KEY=...
```

| Variable | Required for | Purpose |
|---|---|---|
| `GROQ_API_KEY` | Core chat | Groq LLM inference |
| `GOOGLE_API_KEY` | RAG | Gemini document embeddings |
| `TAVILY_API_KEY` | Web search | Current-event and web queries |
| `OPENWEATHER_API_KEY` | Weather | Geocoding and current weather |
| `ALPHA_VANTAGE_API_KEY` | Stock quotes | Live global stock quotes |

Never commit `.env`, API keys, `chatbot.db`, or uploaded RAG data.

### 3. Run the app

```powershell
streamlit run app.py
```

Open `http://localhost:8501`.

## Docker Deployment

### Build and run locally

```powershell
docker build -t agentic-chatbot .
New-Item -ItemType File -Force chatbot.db | Out-Null
docker run --rm -p 8501:8501 --env-file .env -v "${PWD}\chatbot.db:/app/chatbot.db" -v "${PWD}\data:/app/data" agentic-chatbot
```

### Run with Docker Compose

```powershell
docker compose pull
docker compose up -d
```

Health endpoint: `http://localhost:8501/_stcore/health`

Docker Compose persists the SQLite checkpoint database and uploaded RAG data in bind-mounted directories. Back up `chatbot.db` and `data/` before replacing a server.

## CI/CD Deployment Workflow

The pipeline is defined in [.github/workflows/cicd.yml](.github/workflows/cicd.yml).

### Pipeline stages

1. **Validate** — check out source, install dependencies, compile Python, run unittest smoke tests, and audit dependencies.
2. **Publish** — build the Docker image with BuildKit cache and push SHA and `latest` tags to GHCR.
3. **Scan** — inspect the published image with Trivy and fail on unfixed critical or high vulnerabilities.
4. **Deploy** — when repository variable `DEPLOY_ENABLED=true`, deploy through SSH to a Linux VPS.
5. **Verify** — poll the Streamlit health endpoint until the new container is ready.

Pull requests run validation only. Pushes to `main` run the complete publish and scan flow.

### Required GitHub configuration

Create these **Repository secrets**:

| Secret | Purpose |
|---|---|
| `GROQ_API_KEY` | Runtime Groq access |
| `GOOGLE_API_KEY` | Runtime Gemini embedding access |
| `TAVILY_API_KEY` | Runtime web search |
| `OPENWEATHER_API_KEY` | Runtime weather access |
| `ALPHA_VANTAGE_API_KEY` | Runtime stock quote access |
| `DEPLOY_HOST` | VPS hostname or IP |
| `DEPLOY_USER` | VPS SSH username |
| `DEPLOY_SSH_KEY` | Private SSH key |
| `DEPLOY_PORT` | Optional SSH port |
| `DEPLOY_PATH` | Directory containing `docker-compose.yml` |

Create this **Repository variable**:

| Variable | Value |
|---|---|
| `DEPLOY_ENABLED` | `true` to enable VPS deployment |

Before the first deployment, place `docker-compose.yml` on the VPS at `DEPLOY_PATH`. The workflow writes `.env`, authenticates with GHCR, pulls the image, recreates the container, prunes old images, and checks the health endpoint.

### Streamlit Community Cloud

Alternatively, deploy directly through Streamlit Community Cloud:

1. Add this repository and select `app.py` as the main file.
2. Add secrets to Streamlit's secrets manager using the variable names above.
3. Add `chatbot.db` persistence is suitable only for a local/SaaS ephemeral process; use an external database for guaranteed multi-instance persistence.

Community Cloud does not provide GHCR container deployment. Docker/GHCR deployment is recommended for the production workflow shown above.

## Testing

```powershell
python -m unittest discover -s tests -v
python -m compileall -q app.py backend.py tests
```

To test the Docker image:

```powershell
curl http://localhost:8501/_stcore/health
docker compose ps
docker compose logs --tail=100 agentic-chatbot
```

## Troubleshooting

| Problem | Check |
|---|---|
| `GROQ_API_KEY` not found | `.env` exists and `GROQ_API_KEY` is set |
| RAG tool says no document is uploaded | Attach a PDF or TXT to the current conversation |
| RAG import fails on Windows | The project uses JSON + NumPy cosine search instead of native FAISS binaries |
| Web or stock tools fail | Verify Tavily or Alpha Vantage key and network access |
| Weather tool fails | Verify `OPENWEATHER_API_KEY` and location spelling |
| Conversations are missing | Ensure `chatbot.db` is writable and not deleted |
| Docker container is unhealthy | Check logs, API variables, port 8501, and health endpoint |
| GHCR image cannot be pulled | Authenticate to GHCR or enable package read permissions |
| VPS deployment does not start | Set repository variable `DEPLOY_ENABLED=true` and configure all `DEPLOY_*` secrets |

## Security Notes

- Do not expose API keys in source code or screenshots.
- Rotate a key immediately if it appears in Git history.
- The repository's stock tool uses `ALPHA_VANTAGE_API_KEY` from the environment.
- The purchase tool is a simulation and does not place real trades.
- Restrict the VPS firewall and expose only required ports.

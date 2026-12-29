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
- **Docker deployment:** non-root container, health check, persistent volumes, and Docker Hub publishing
- **CI/CD:** syntax and smoke tests, dependency audit, container build, vulnerability scan, and EC2 self-hosted deployment

## Technology Stack

| Layer | Technology |
|---|---|
| UI | Streamlit 1.67 |
| Agent framework | LangGraph 1.2 |
| LLM | Groq-hosted `openai/gpt-oss-120b` through LangChain OpenAI compatibility |
| Embeddings | Google Gemini Embeddings |
| Search | Tavily |
| Persistence | SQLite through `langgraph-checkpoint-sqlite` |
| Document processing | PyPDF, LangChain text splitters |
| Containerization | Docker and Docker Compose |
| Delivery | GitHub Actions, Docker Hub, and an AWS EC2 self-hosted runner |

## Project Structure

```text
app.py                         # Streamlit UI and session/thread orchestration
backend.py                     # LangGraph graph, tools, RAG, and SQLite checkpointing
requirements.txt               # Pinned Python dependencies
Dockerfile                     # Production container image
docker-compose.yml             # Local and EC2 container/volume configuration
.env.example                   # Required environment variables
.github/workflows/cicd.yml     # Validation, publish, scan, and deploy pipeline
tests/test_smoke.py            # Standard-library smoke tests
data/rag/<thread-id>/          # Per-conversation uploaded files and RAG index
chatbot.db                     # Local runtime LangGraph checkpoints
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
APP_PORT=8501
GROQ_API_KEY=...
GOOGLE_API_KEY=...
TAVILY_API_KEY=...
OPENWEATHER_API_KEY=...
ALPHA_VANTAGE_API_KEY=...
```

| Variable | Required for | Purpose |
|---|---|---|
| `DOCKERHUB_USERNAME` | Docker Compose | Docker Hub account namespace for the image |
| `IMAGE_REPOSITORY` | Docker Compose | Docker Hub repository name |
| `IMAGE_TAG` | Docker Compose | Image tag to pull; defaults to `latest` |
| `DEPLOY_PATH` | Docker Compose | Host directory for persistent database and RAG data |
| `APP_PORT` | Docker host port | External port used for Streamlit |
| `GROQ_API_KEY` | Core chat | Groq LLM inference |
| `GOOGLE_API_KEY` | Application startup and RAG | Gemini document embeddings |
| `TAVILY_API_KEY` | Application startup and web search | Current-event and web queries |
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
New-Item -ItemType Directory -Force data | Out-Null
docker run --rm -p 8501:8501 --env-file .env -v "${PWD}\data:/app/data" agentic-chatbot
```

### Run with Docker Compose

```powershell
docker compose pull
docker compose up -d
```

Health endpoint: `http://localhost:8501/_stcore/health`

Docker Compose persists the SQLite database (including its WAL files) and uploaded RAG data in the bind-mounted `data/` directory. Back up `data/` before replacing a server.

## CI/CD Deployment Workflow

The pipeline is defined in [.github/workflows/cicd.yml](.github/workflows/cicd.yml).

### Pipeline stages

1. **Validate** — install Python dependencies, compile the application, run smoke tests, and audit dependencies. The audit temporarily excludes the unfixed Pillow `CVE-2026-137940` advisory; this app does not use Pillow's affected `ImageMath` operations.
2. **Build** — build the Docker image on every pull request without publishing it.
3. **Publish and scan** — on pushes to `main`, publish `sha-<commit>` and `latest` tags to Docker Hub, then scan the immutable image digest with Trivy.
4. **Deploy** — the `production` job runs on the EC2 self-hosted runner, pulls the commit-specific image, updates the Compose service, and waits for the health check. If deployment fails, it attempts to restore the previous image.

The deployment uses a single EC2 instance and container. The image is pulled before replacing the running container to minimize interruption; a single-container update can still cause a short restart gap. Use a reverse proxy/load balancer with blue-green instances if zero-downtime deployment is required.

### GitHub configuration

Create `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` as **repository or organization
secrets** because the `publish` job needs them and does not use the `production`
environment. Add the application secrets to either repository secrets or the
`production` environment:

| Secret | Purpose |
|---|---|
| `DOCKERHUB_USERNAME` | Docker Hub account that owns `agentic-chatbot-langgraph` |
| `DOCKERHUB_TOKEN` | Docker Hub access token with read/write access |
| `GROQ_API_KEY` | Required at runtime for chat |
| `GOOGLE_API_KEY` | Gemini embeddings for RAG |
| `TAVILY_API_KEY` | Web search |
| `OPENWEATHER_API_KEY` | Weather lookup |
| `ALPHA_VANTAGE_API_KEY` | Stock quotes |
| `LANGSMITH_TRACING` | Optional; set to `true` to enable LangSmith tracing |
| `LANGSMITH_ENDPOINT` | Optional LangSmith API endpoint |
| `LANGSMITH_API_KEY` | Optional LangSmith API key |
| `LANGSMITH_PROJECT` | Optional LangSmith project name |

`GROQ_API_KEY`, `GOOGLE_API_KEY`, and `TAVILY_API_KEY` are required because the corresponding clients initialize when the backend loads. `OPENWEATHER_API_KEY` and `ALPHA_VANTAGE_API_KEY` may be omitted if those tools are unused. Do not create AWS access-key secrets: the workflow deploys directly on EC2 and does not call AWS APIs.

LangSmith tracing is optional and disabled unless `LANGSMITH_TRACING` is set to `true`. Enabling it sends traces, which can include prompts and model outputs, to the configured LangSmith service.

Optional **Repository variables**:

| Variable | Default | Purpose |
|---|---|---|
| `DEPLOY_PATH` | `/opt/agentic-chatbot` | Absolute directory for persistent database and RAG data |
| `APP_PORT` | `8501` | Host port exposed by the container |

Create a Docker Hub repository named `agentic-chatbot-langgraph` under the account in `DOCKERHUB_USERNAME`.

### Prepare the EC2 instance

Use an Ubuntu EC2 instance with outbound internet access. Install Docker Engine and the Docker Compose v2 plugin by following Docker's official Ubuntu installation guide. The runner account needs Docker socket access (equivalent to root access); use a dedicated account and restrict repository write access.

Prepare persistent storage for the container's non-root UID/GID `10001` (replace the path if you set `DEPLOY_PATH`):

```bash
DEPLOY_PATH=/opt/agentic-chatbot
sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 0750 "$DEPLOY_PATH"
sudo install -d -o 10001 -g 10001 -m 0755 "$DEPLOY_PATH/data"
sudo touch "$DEPLOY_PATH/data/chatbot.db"
sudo chown 10001:10001 "$DEPLOY_PATH/data/chatbot.db"
sudo chmod 0664 "$DEPLOY_PATH/data/chatbot.db"
```

Install the self-hosted runner account in the Docker group, then restart its session/service so the new group membership applies:

```bash
sudo usermod -aG docker "$(id -un)"
docker version
docker compose version
```

In the repository, open **Settings → Actions → Runners → New self-hosted runner**, select **Linux x64**, and follow the displayed download/configuration commands on EC2. Configure the runner with the additional label `ec2` (the default `self-hosted`, `linux`, and `x64` labels are also required), then install and start it as a service:

```bash
./config.sh --url https://github.com/OWNER/REPOSITORY --token ONE_TIME_TOKEN --labels ec2
sudo ./svc.sh install "$(id -un)"
sudo ./svc.sh start
```

Use the repository URL and short-lived registration token displayed by GitHub; do not save that token in the repository. Confirm the runner shows **Online** in repository settings.

### Deploy and verify

1. Protect `main` with required review/status checks. The workflow only deploys commits pushed to `main`; pull requests build and test but do not access the EC2 runner or publish images.
2. Add the secrets and optional variables above.
3. In the EC2 security group, allow inbound TCP `8501` from the client IP ranges that need access. Restrict SSH to administrators. The app will be reachable at `http://EC2_PUBLIC_IP:8501/`; use HTTPS via a reverse proxy for public production access.
4. Push a commit to `main`. The **Actions** page should show validation, Docker Hub publish/scan, and EC2 deploy in sequence.
5. On EC2, verify the container and health endpoint:

```bash
docker ps --filter label=com.docker.compose.project=agentic-chatbot
curl --fail http://127.0.0.1:8501/_stcore/health
```

The workflow keeps persistent files outside the checked-out repository and uses the commit SHA tag for deployment. On deployment failure, the job prints Compose status and the latest 100 log lines before attempting rollback; inspect `docker compose logs --tail=100` on EC2 for further diagnosis. A failed health check causes an attempt to restore the previous deployed image.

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
| Conversations are missing | For Docker, ensure `data/chatbot.db` and its directory are writable and persistent; local runs use `chatbot.db` |
| Docker container is unhealthy | Check logs, API variables, port 8501, and health endpoint |
| Docker Hub image cannot be pulled | Verify `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, and repository visibility |
| EC2 deployment job stays queued | Check that the runner is online and has `self-hosted`, `linux`, `x64`, and `ec2` labels |
| EC2 deployment fails its health check | Check `docker compose logs`, app secrets, port `8501`, and persistent path ownership by UID `10001` |

## Security Notes

- Do not expose API keys in source code or screenshots.
- Rotate a key immediately if it appears in Git history.
- The repository's stock tool uses `ALPHA_VANTAGE_API_KEY` from the environment.
- The purchase tool is a simulation and does not place real trades.
- Restrict the EC2 security group and expose only required ports.

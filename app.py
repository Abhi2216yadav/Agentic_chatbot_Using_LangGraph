import uuid
from pathlib import Path

import streamlit as st
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.types import Command

import backend as backend  


# -------------------- Page setup --------------------
st.set_page_config(
    page_title="Agentic Chatbot with LangGraph",
    page_icon="🤖",
    layout="wide",
)

DATA_DIR = Path("data")
RAG_DIR = DATA_DIR / "rag"
RAG_DIR.mkdir(parents=True, exist_ok=True)


# -------------------- Session state --------------------
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())

if "pending_interrupts" not in st.session_state:
    st.session_state.pending_interrupts = []

if "notice" not in st.session_state:
    st.session_state.notice = None


def get_config():
    return {"configurable": {"thread_id": st.session_state.thread_id}}


def get_thread_rag_path():
    return RAG_DIR / st.session_state.thread_id


def activate_thread_retriever():
    """Select this conversation's RAG index before every graph invocation."""
    index_file = get_thread_rag_path() / "rag_store.json"
    if index_file.exists():
        backend.set_active_rag_index(str(get_thread_rag_path()))
    else:
        # Prevent a previous conversation's documents from leaking into this one.
        backend.retriever = None


def graph_messages(thread_id=None):
    """Read persisted messages from a LangGraph checkpoint."""
    config = (
        get_config()
        if thread_id is None
        else {"configurable": {"thread_id": thread_id}}
    )
    snapshot = backend.chatbot.get_state(config)
    return snapshot.values.get("messages", []) if snapshot.values else []


def conversation_title(thread_id):
    """Use the first user message as a readable sidebar label."""
    for message in graph_messages(thread_id):
        if isinstance(message, HumanMessage):
            content = message.content
            if isinstance(content, list):
                content = " ".join(
                    str(part.get("text", part))
                    if isinstance(part, dict)
                    else str(part)
                    for part in content
                )
            title = str(content).strip().replace("\n", " ")
            if title:
                return title[:37].rsplit(" ", 1)[0] + "..." if len(title) > 40 else title
    return "New conversation"


def save_interrupts(result):
    interrupts = result.get("__interrupt__", ())
    st.session_state.pending_interrupts = [
        {"id": item.id, "prompt": str(item.value)}
        for item in interrupts
    ]


def render_message(message):
    if isinstance(message, HumanMessage):
        role = "user"
    elif isinstance(message, AIMessage):
        role = "assistant"
    elif isinstance(message, ToolMessage):
        # Tool output is useful for transparency; show it as an expandable trace.
        with st.expander(f"🔧 Tool result: {message.name or 'tool'}"):
            st.write(message.content)
        return
    else:
        return

    content = message.content
    if isinstance(content, list):
        content = "\n".join(
            str(part.get("text", part)) if isinstance(part, dict) else str(part)
            for part in content
        )

    if content:
        with st.chat_message(role):
            st.markdown(str(content))


def start_new_chat():
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.pending_interrupts = []
    st.session_state.notice = None
    backend.retriever = None


# -------------------- Sidebar --------------------
with st.sidebar:
    st.title("🤖 Agentic Assistant")
    st.caption("LangGraph · RAG · Tools · Human-in-the-Loop")

    if st.button("＋ New conversation", use_container_width=True):
        start_new_chat()
        st.rerun()

    st.divider()
    st.subheader("Conversations")

    try:
        saved_threads = list(
            dict.fromkeys(
                [*backend.get_all_threads(), st.session_state.thread_id]
            )
        )
        thread_timestamps = {
            thread: backend.chatbot.get_state(
                {"configurable": {"thread_id": thread}}
            ).created_at
            for thread in saved_threads
        }
        saved_threads.sort(
            key=lambda thread: (
                thread_timestamps[thread] is None,
                thread_timestamps[thread] or "",
            ),
            reverse=True,
        )
    except Exception as exc:
        saved_threads = []
        st.warning(f"Could not load saved conversations: {exc}")

    for thread in saved_threads:
        label = f"Chat: {conversation_title(thread)}"
        if st.button(
            label,
            key=f"thread_{thread}",
            use_container_width=True,
            type="primary" if thread == st.session_state.thread_id else "secondary",
        ):
            st.session_state.thread_id = thread
            st.session_state.pending_interrupts = []
            st.session_state.notice = None
            st.rerun()

    st.caption(f"Conversation ID: {st.session_state.thread_id}")


# -------------------- Main chat area --------------------
st.title("🤖Agentic Chatbot with LangGraph")
st.caption("Ask questions, search the web, use tools, or request document-based answers.")

if st.session_state.notice:
    st.info(st.session_state.notice)
    st.session_state.notice = None

# Display persisted conversation
try:
    activate_thread_retriever()
    for msg in graph_messages():
        render_message(msg)
except Exception as exc:
    st.error(f"Could not load conversation: {exc}")


# -------------------- HITL approval panel --------------------
if st.session_state.pending_interrupts:
    st.warning("⏸️ The agent is waiting for your decision.")

    for index, pending in enumerate(st.session_state.pending_interrupts):
        st.info(pending["prompt"])

        col1, col2 = st.columns(2)

        with col1:
            if st.button(
                "✅ Approve",
                key=f"approve_{pending['id']}",
                use_container_width=True,
            ):
                try:
                    activate_thread_retriever()
                    with st.spinner("Resuming agent..."):
                        result = backend.chatbot.invoke(
                            Command(resume={pending["id"]: "yes"}),
                            config=get_config(),
                        )
                    save_interrupts(result)
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not resume the agent: {exc}")

        with col2:
            if st.button(
                "❌ Reject",
                key=f"reject_{pending['id']}",
                use_container_width=True,
            ):
                try:
                    activate_thread_retriever()
                    with st.spinner("Sending rejection..."):
                        result = backend.chatbot.invoke(
                            Command(resume={pending["id"]: "no"}),
                            config=get_config(),
                        )
                    save_interrupts(result)
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not resume the agent: {exc}")


# -------------------- Chat input --------------------
if not st.session_state.pending_interrupts:
    # Keep document attachment in the message composer, beside the chat flow.
    chat_submission = st.chat_input(
        "Message your AI assistant or attach documents...",
        accept_file="multiple",
        file_type=["pdf", "txt"],
    )

    if chat_submission:
        user_input = chat_submission.text.strip()
        uploaded_files = chat_submission.files

        if uploaded_files:
            try:
                thread_dir = get_thread_rag_path()
                thread_dir.mkdir(parents=True, exist_ok=True)

                paths = []
                for uploaded in uploaded_files:
                    destination = thread_dir / Path(uploaded.name).name
                    destination.write_bytes(uploaded.getvalue())
                    paths.append(str(destination))

                with st.spinner("Reading, chunking and embedding documents..."):
                    backend.ingest_rag_documents(paths, str(thread_dir))
                    backend.set_active_rag_index(str(thread_dir))

                st.toast(
                    f"{len(uploaded_files)} document(s) added to this conversation.",
                    icon="📎",
                )
            except Exception as exc:
                st.error(f"Document processing failed: {exc}")
                st.stop()

            # File-only messages are persisted so they also get a readable title.
            if not user_input:
                user_input = (
                    "I uploaded these document(s): "
                    + ", ".join(file.name for file in uploaded_files)
                    + ". Please use them to answer my questions."
                )

        if not user_input:
            st.stop()

        with st.chat_message("user"):
            st.markdown(user_input)

        try:
            activate_thread_retriever()
            with st.chat_message("assistant"):
                with st.spinner("Thinking and using tools..."):
                    result = backend.chatbot.invoke(
                        {"messages": [HumanMessage(content=user_input)]},
                        config=get_config(),
                    )

            save_interrupts(result)
            st.rerun()

        except Exception as exc:
            st.error(f"Agent execution failed: {exc}")

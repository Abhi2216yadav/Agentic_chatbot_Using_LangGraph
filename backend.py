from langgraph.graph import StateGraph, START, END
from typing import TypedDict, Annotated
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph.message import add_messages
from dotenv import load_dotenv
from langgraph.checkpoint.sqlite import SqliteSaver

from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import interrupt, Command
from langchain_tavily import TavilySearch
from langchain_core.tools import tool
from typing import Any
import requests
import math
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_core.documents import Document
import os
import sqlite3
from pathlib import Path
import json
import numpy as np

load_dotenv()

llm = ChatOpenAI(
    model="openai/gpt-oss-120b",
    base_url="https://api.groq.com/openai/v1",
    api_key=os.environ["GROQ_API_KEY"],
)

# Embedding model 
embeddings = GoogleGenerativeAIEmbeddings(
    model="gemini-embedding-001"
)

retriever = None


class LocalDocumentRetriever:
    """Searches locally saved document embeddings without native FAISS binaries."""

    # Why: Windows App Control can block FAISS's native DLL even after a normal installation.
    # Work: keeps document chunks and their embeddings in memory and returns the most similar chunks.
    def __init__(self, documents: list[Document], vectors: list[list[float]]):
        self.documents = documents
        self.vectors = np.asarray(vectors, dtype=np.float32)

    # Why: rag_tool needs the same invoke interface as a LangChain retriever.
    # Work: embeds a query, calculates cosine similarity, and returns up to four matching chunks.
    def invoke(self, query: str) -> list[Document]:
        if not self.documents:
            return []

        query_vector = np.asarray(embeddings.embed_query(query), dtype=np.float32)
        document_norms = np.linalg.norm(self.vectors, axis=1)
        query_norm = np.linalg.norm(query_vector)
        similarities = self.vectors @ query_vector / np.maximum(
            document_norms * query_norm, 1e-12
        )
        top_indices = np.argsort(similarities)[-4:][::-1]
        return [self.documents[index] for index in top_indices]


# Why: language models cannot search raw files directly.
# Work: loads uploaded files, splits their text into chunks, embeds the chunks,
# and saves a FAISS vector store index for semantic search.
def ingest_rag_documents(file_paths: list[str], index_path: str) -> None:
    """Create a searchable local index from uploaded PDF or text files."""
    docs = []
    for file_path in file_paths:
        suffix = Path(file_path).suffix.lower()
        loader = PyPDFLoader(file_path) if suffix == ".pdf" else TextLoader(
            file_path, encoding="utf-8", autodetect_encoding=True
        )
        docs.extend(loader.load())

    if not docs:
        raise ValueError("The uploaded files did not contain any readable text.")

    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap = 200)
    chunks = splitter.split_documents(docs)
    vectors = embeddings.embed_documents([chunk.page_content for chunk in chunks])

    index_directory = Path(index_path)
    index_directory.mkdir(parents=True, exist_ok=True)
    index_data = {
        "documents": [
            {"page_content": chunk.page_content, "metadata": chunk.metadata}
            for chunk in chunks
        ],
        "vectors": vectors,
    }
    with (index_directory / "rag_store.json").open("w", encoding="utf-8") as file:
        json.dump(index_data, file, ensure_ascii=False, default=str)


# Why: the RAG tool needs a query interface for a saved document index.
# Work: loads the portable local index and returns a retriever that finds the four closest chunks.
def get_retriever(index_path: str):
    index_file = Path(index_path) / "rag_store.json"
    with index_file.open("r", encoding="utf-8") as file:
        index_data = json.load(file)

    documents = [
        Document(
            page_content=item["page_content"],
            metadata=item.get("metadata", {}),
        )
        for item in index_data["documents"]
    ]
    return LocalDocumentRetriever(documents, index_data["vectors"])


# Why: one backend serves multiple chats, each with different uploaded documents.
# Work: selects the current chat's retriever for the RAG tool to use.
def set_active_rag_index(index_path: str) -> None:
    """Select the current conversation's document index for rag_tool."""
    global retriever
    retriever = get_retriever(index_path)

# Why: the agent needs a callable tool to answer questions using uploaded documents.
# Work: retrieves relevant document chunks and formats their source, page, and content for the model.
@tool
def rag_tool(query: str) -> str:
    """
    Retrieve relevant information from the PDF document.

    Use this tool when the user asks factual or conceptual questions
    that may be answered using the stored PDF documents.

    Args:
        query: The question or search query used to retrieve PDF content.
    """

    if retriever is None:
        return "No document is uploaded for this conversation yet."

    documents = retriever.invoke(query)

    if not documents:
        return "No relevant information was found in the PDF."

    formatted_documents = []

    for index, document in enumerate(documents, start=1):
        source = document.metadata.get("source", "Unknown source")
        page = document.metadata.get("page", "Unknown page")

        formatted_documents.append(
            f"Document {index}\n"
            f"Source: {source}\n"
            f"Page: {page}\n"
            f"Content: {document.page_content}"
        )

    return "\n\n".join(formatted_documents)


# Tools
search_tool = TavilySearch(
    max_results=5,
    topic="general",
    search_depth="advanced"
)

#Tools

# Why: mathematical expressions should be evaluated reliably instead of guessed by the model.
# Work: evaluates a restricted set of safe math operations and returns the result or an error message.
@tool
def calculator(expression: str) -> str:
    """
    Useful for simple math calculations.
    Input should be a valid math expression.
    Example: 2 + 2, math.sqrt(16), 10 * 5
    """

    try:
        allowed = {
            "math": math,
            "abs": abs,
            "round": round,
            "min": min,
            "max": max,
            "sum": sum
        }

        result = eval(expression, {"__builtins__": {}}, allowed)
        return str(result)

    except Exception as e:
        return f"Calculation error: {str(e)}"


# Why: stock values change and should come from a live data source.
# Work: requests the current global quote for the supplied stock symbol from Alpha Vantage.
@tool
def get_stock_price(symbol: str) -> dict:
    """
    Fetch latest stock price for a given symbol (e.g. 'AAPL', 'TSLA') 
    using Alpha Vantage with API key in the URL.
    """
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")
    if not api_key:
        return {"error": "Stock API key is missing. Set ALPHA_VANTAGE_API_KEY."}

    url = f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}&apikey={api_key}"
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    return r.json()

@tool
def purchase_stock(symbol: str, quantity: int) -> dict:
    """
    Simulate purchasing a given quantity of a stock symbol.

    HUMAN-IN-THE-LOOP:
    Before confirming the purchase, this tool will interrupt
    and wait for a human decision ("yes" / anything else).
    """
    # This pauses the graph and returns the value passed in `resume`
    decision = interrupt(f"Approve buying {quantity} shares of {symbol}? (yes/no): ")

    if isinstance(decision, str) and decision.lower() == "yes":
        return {
            "status": "success",
            "message": f"Purchase order placed for {quantity} shares of {symbol}.",
            "symbol": symbol,
            "quantity": quantity,
        }
    else:
        return {
            "status": "cancelled",
            "message": f"Purchase of {quantity} shares of {symbol} was declined by human.",
            "symbol": symbol,
            "quantity": quantity,
        }


# Why: weather is time-sensitive and must be looked up rather than inferred by the model.
# Work: resolves a location to coordinates, retrieves its current weather, and formats a readable report.
@tool
def get_current_weather(location: str) -> str:
    """
    Get the current real-time weather for a given city or location.

    Args:
        location: City or location name, for example:
                  "Dhaka", "London, UK", or "New York, US".

    Returns:
        A formatted current weather report.
    """

    api_key = os.getenv("OPENWEATHER_API_KEY")

    if not api_key:
        return (
            "Weather API key is missing. "
            "Set the OPENWEATHER_API_KEY environment variable."
        )

    try:
        # Step 1: Convert the location name into latitude and longitude
        geocoding_url = "https://api.openweathermap.org/geo/1.0/direct"

        geocoding_params = {
            "q": location,
            "limit": 1,
            "appid": api_key,
        }

        geo_response = requests.get(
            geocoding_url,
            params=geocoding_params,
            timeout=10,
        )
        geo_response.raise_for_status()

        locations: list[dict[str, Any]] = geo_response.json()

        if not locations:
            return f"Could not find the location: {location}"

        latitude = locations[0]["lat"]
        longitude = locations[0]["lon"]
        resolved_name = locations[0].get("name", location)
        country = locations[0].get("country", "")
        state = locations[0].get("state", "")

        # Step 2: Get current weather using latitude and longitude
        weather_url = "https://api.openweathermap.org/data/2.5/weather"

        weather_params = {
            "lat": latitude,
            "lon": longitude,
            "appid": api_key,
            "units": "metric",
        }

        weather_response = requests.get(
            weather_url,
            params=weather_params,
            timeout=10,
        )
        weather_response.raise_for_status()

        weather_data = weather_response.json()

        temperature = weather_data["main"]["temp"]
        feels_like = weather_data["main"]["feels_like"]
        humidity = weather_data["main"]["humidity"]
        pressure = weather_data["main"]["pressure"]
        description = weather_data["weather"][0]["description"]
        wind_speed = weather_data.get("wind", {}).get("speed", "N/A")
        visibility_meters = weather_data.get("visibility")

        visibility_km = (
            round(visibility_meters / 1000, 1)
            if visibility_meters is not None
            else "N/A"
        )

        location_parts = [resolved_name]

        if state:
            location_parts.append(state)

        if country:
            location_parts.append(country)

        display_location = ", ".join(location_parts)

        return (
            f"Current weather in {display_location}:\n"
            f"- Condition: {description.title()}\n"
            f"- Temperature: {temperature}°C\n"
            f"- Feels like: {feels_like}°C\n"
            f"- Humidity: {humidity}%\n"
            f"- Pressure: {pressure} hPa\n"
            f"- Wind speed: {wind_speed} m/s\n"
            f"- Visibility: {visibility_km} km"
        )

    except requests.Timeout:
        return "The weather service request timed out. Please try again."

    except requests.HTTPError as error:
        status_code = error.response.status_code if error.response else "unknown"

        if status_code == 401:
            return "The OpenWeather API key is invalid or inactive."

        return f"Weather API returned an HTTP error: {status_code}"

    except requests.RequestException as error:
        return f"Could not connect to the weather service: {error}"

    except (KeyError, TypeError, ValueError) as error:
        return f"Unexpected weather API response: {error}"

# Make tool list bind
tools = [search_tool,calculator, get_stock_price,get_current_weather, rag_tool, purchase_stock]

# Make the LLM tool-aware
llm_with_tools = llm.bind_tools(tools)

#State
class ChatState(TypedDict):

    messages: Annotated[list[BaseMessage], add_messages]

# Nodes 1
# Why: this is the graph step that decides whether to answer directly or call a tool.
# Work: adds operating instructions to the chat history and invokes the tool-aware language model.
def chat_node(state: ChatState):
    """LLM node that may answer or request a tool call."""
    system_message = SystemMessage(
        content=(
            "You are a helpful AI assistant with access to tools.\n\n"
            "Available tools:\n"
            "- Use `rag_tool` for questions about the uploaded PDF or document. "
            "Always retrieve relevant document content before answering PDF-related questions.\n"
            "- Use `search_tool` for current events, recent information, or information "
            "that requires an internet search.\n"
            "- Use `calculator` for mathematical calculations. Do not calculate complex "
            "expressions manually when the calculator is available.\n"
            "- Use `get_stock_price` when the user asks for the current price of a stock.\n"
            "- Use `get_current_weather` when the user asks about current weather for a location.\n\n"
            "Answer general questions directly when no tool is required. "
            "Do not invent information from the uploaded document. "
            "If the user asks about a PDF but no document is available, ask them to upload a PDF. "
            "After receiving a tool result, provide a clear and helpful final answer."
        )
    )

    messages = [
        system_message,
        *state["messages"]
    ]

    response = llm_with_tools.invoke(messages)

    return {"messages": [response]}

#Node 2 - tool node

tool_node = ToolNode(tools)

#checkpointer

conn = sqlite3.connect(
    database=os.getenv("CHATBOT_DB_PATH", "chatbot.db"),
    check_same_thread=False,
)
checkpoint = SqliteSaver(conn) # store in the aqlite3 

# graph
graph = StateGraph(ChatState)

#add nodes
graph.add_node('chat_node', chat_node)
graph.add_node('tools', tool_node)

#add edges
graph.add_edge(START, 'chat_node')
graph.add_conditional_edges("chat_node", tools_condition)
graph.add_edge('tools', 'chat_node')

chatbot = graph.compile(checkpointer=checkpoint)

#Helper funtions for Streamlit fronted
# Why: the Streamlit sidebar must show conversations saved before an app restart.
# Work: reads checkpoint metadata and returns every unique conversation thread ID.
def get_all_threads():
    all_threads = set()
    for ckpt in checkpoint.list(None):
        all_threads.add(ckpt.config['configurable']['thread_id'])

    return list(all_threads)


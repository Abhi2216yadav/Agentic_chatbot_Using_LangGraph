import os
import unittest

os.environ.setdefault("GROQ_API_KEY", "test-key")
os.environ.setdefault("GOOGLE_API_KEY", "test-key")
os.environ.setdefault("TAVILY_API_KEY", "test-key")


class BackendSmokeTests(unittest.TestCase):
    def test_calculator(self):
        import backend

        self.assertEqual(backend.calculator.invoke("2 + 2"), "4")
        self.assertIn("Calculation error", backend.calculator.invoke("unknown(1)"))

    def test_document_store_retriever(self):
        import backend
        import numpy as np
        from langchain_core.documents import Document

        retriever = backend.LocalDocumentRetriever(
            [Document(page_content="hello"), Document(page_content="world")],
            [[1.0, 0.0], [0.0, 1.0]],
        )
        original_embed_query = backend.embeddings.embed_query
        backend.embeddings.embed_query = lambda _query: [1.0, 0.0]
        try:
            results = retriever.invoke("hello")
        finally:
            backend.embeddings.embed_query = original_embed_query

        self.assertEqual(results[0].page_content, "hello")


if __name__ == "__main__":
    unittest.main()

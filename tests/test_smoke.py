import os
import unittest

os.environ.setdefault("GROQ_API_KEY", "test-key")
os.environ.setdefault("GOOGLE_API_KEY", "test-key")
os.environ.setdefault("TAVILY_API_KEY", "test-key")


class BackendSmokeTests(unittest.TestCase):
    def tearDown(self):
        import backend

        if hasattr(backend, "conn"):
            backend.conn.close()

    def test_calculator(self):
        import backend

        self.assertEqual(backend.calculator.invoke("2 + 2"), "4")
        self.assertIn("Calculation error", backend.calculator.invoke("unknown(1)"))

    def test_document_store_retriever(self):
        import backend
        from langchain_core.documents import Document
        from unittest.mock import patch

        retriever = backend.LocalDocumentRetriever(
            [Document(page_content="hello"), Document(page_content="world")],
            [[1.0, 0.0], [0.0, 1.0]],
        )
        with patch.object(
            type(backend.embeddings),
            "embed_query",
            lambda _self, _query: [1.0, 0.0],
        ):
            results = retriever.invoke("hello")

        self.assertEqual(results[0].page_content, "hello")


if __name__ == "__main__":
    unittest.main()

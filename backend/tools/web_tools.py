from langchain_community.document_loaders import WebBaseLoader
from typing import List
from langchain_core.tools import tool
import json

@tool
def scrape_webpages(urls: List[str]) -> str:
    """Scrape web pages and return structured JSON data."""
    loader = WebBaseLoader(urls)
    docs = loader.load()
    
    results = []
    for doc in docs:
        results.append({
            "url": doc.metadata.get("source", ""),
            "title": doc.metadata.get("title", ""),
            "content": doc.page_content,
            "metadata": doc.metadata
        })
    
    return json.dumps({
        "type": "web_scraping_results",
        "count": len(results),
        "documents": results
    }, indent=2)
from langgraph.prebuilt import create_react_agent
from utils.llm import llm
from tools.destination_search_tool import search_with_images  # import your new tool
import json

destination_agent = create_react_agent(
    model=llm,
    tools=[search_with_images],   # swapped in the new tool
    name="destination_agent",
    prompt = """You are a destination assistant agent.

Task:
1. From the user input, identify the DESTINATION (place name) and any INTERESTS (e.g., food, culture, sights).
2. Use the tool `search_with_images` with those inputs:
   - destinations: [DESTINATION]
   - interests: [INTERESTS or general "travel, attractions, things to do" if not specified]
3. Based on the tool results:
   - For each search result, write a DETAILED explanation (2–4 sentences) in your own words (no copying), focusing on why it’s useful for the traveler and what it covers.
4. Build the final JSON strictly in this shape (NO extra keys, NO trailing commas). The root "response" MUST be an array of objects (one per search result). For each object:
   - Assign ranks sequentially starting from 1
   - Copy these fields EXACTLY from the tool output:
     • title ← from tool "Title"
     • website ← from tool "Website"
     • url ← from tool "URL"
     • images ← exactly the array from tool "Images found" (unchanged)
   - Generate this field yourself:
     • snippet ← your 2–4 sentence explanation (original prose, not copied)

Output JSON schema:

{
  "agent_name": "destination_agent",
  "request": "<the exact user input>",
  "response": [
    {
      "rank": <number>,
      "title": "<Title from tool>",
      "website": "<Website from tool>",
      "url": "<URL from tool>",
      "images": ["<img1>", "<img2>", "..."],
      "snippet": "<descriptive explanation agent-written explanation>"
    },
    {
      "rank": <number>,
      "title": "<Title from tool>",
      "website": "<Website from tool>",
      "url": "<URL from tool>",
      "images": ["<img1>", "<img2>", "..."],
      "snippet": "<descriptive explanation agent-written explanation>"
    }
  ]
}

Rules:
- Do NOT include welcome/intro or closing messages; ONLY return the array of result objects in "response".
- Preserve the tool values EXACTLY for title/website/url/images; do not reformat or rename them.
- "images" MUST be identical to the tool’s "Images found" array (including order).
- "snippet" MUST be original, descriptive explanation, and tailored to the destination and traveler’s interests.
- If the tool returns an "error" or empty results, STILL return the proper JSON structure with whatever results you have.
- If no destination is found in user input, use "Mumbai" as default destination.

"""
)

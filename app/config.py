
# from langchain_google_genai import ChatGoogleGenerativeAI
# import os
# from dotenv import load_dotenv
# import warnings

# load_dotenv()

# gemini_api_key = os.getenv("GEMINI_API_KEY")

# llm = ChatGoogleGenerativeAI(
#     model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
#     api_key=gemini_api_key,
#     temperature=float(os.getenv("GEMINI_TEMPERATURE", 0))
# )

# app/config.py

from google import genai
import os
import asyncio
from dotenv import load_dotenv

load_dotenv()

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)

MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


async def call_llm(prompt: str):
    loop = asyncio.get_event_loop()

    response = await loop.run_in_executor(
        None,
        lambda: client.models.generate_content(
            model=MODEL,
            contents=prompt
        )
    )

    return response.text
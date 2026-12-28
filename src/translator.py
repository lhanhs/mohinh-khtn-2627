import asyncio
from googletrans import Translator

async def translate_text(text: str, src: str = "en", dest: str = "vi") -> str:
    async with Translator() as translator:
        result = await translator.translate(
            text,
            src=src,
            dest=dest
        )
        return result.text

# USAGE: import and do translated = await translate_text("Your chatbot summary goes here.")
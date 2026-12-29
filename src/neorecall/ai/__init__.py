"""AI summarization package."""

from neorecall.ai.base import LLMConfigurationError, LLMError, LLMProvider, LLMProviderError
from neorecall.ai.chunking import PreparedMessage, chunk_messages, format_message_line
from neorecall.ai.openai_compatible import OpenAICompatibleProvider
from neorecall.ai.schemas import CatchupSummary, MentionItem
from neorecall.ai.summarizer import ConversationSummarizer

__all__ = [
    "CatchupSummary",
    "ConversationSummarizer",
    "LLMConfigurationError",
    "LLMError",
    "LLMProvider",
    "LLMProviderError",
    "MentionItem",
    "OpenAICompatibleProvider",
    "PreparedMessage",
    "chunk_messages",
    "format_message_line",
]

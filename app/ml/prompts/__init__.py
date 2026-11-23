# app/ml/prompts/__init__.py
# Ekspor semua template prompt
from .llm_prompts import (
    EXTRACTION_SYSTEM_PROMPT,
    build_extraction_prompt,
    CORRECTION_SYSTEM_PROMPT,
    build_correction_prompt,
    INGREDIENT_NER_PROMPT,
    build_ner_prompt,
)
from .rag_prompts import (
    RAG_SYSTEM_PROMPT,
    build_rag_prompt,
    REFUSAL_RESPONSE,
    CITATION_INSTRUCTION,
    build_standalone_question_prompt,
)

__all__ = [
    "EXTRACTION_SYSTEM_PROMPT",
    "build_extraction_prompt",
    "CORRECTION_SYSTEM_PROMPT",
    "build_correction_prompt",
    "INGREDIENT_NER_PROMPT",
    "build_ner_prompt",
    "RAG_SYSTEM_PROMPT",
    "build_rag_prompt",
    "REFUSAL_RESPONSE",
    "CITATION_INSTRUCTION",
    "build_standalone_question_prompt",
]

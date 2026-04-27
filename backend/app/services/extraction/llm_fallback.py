from app.services.chat_service import answer_question


def extract_with_llm(raw_text: str) -> dict:
    # Simple fallback placeholder: can be replaced by structured extraction prompt.
    question = "Extract logistics fields as JSON from this text."
    return {"llm_raw": answer_question(question, {"status": "N/A", "issues": []}, [{"raw_text": raw_text}])}

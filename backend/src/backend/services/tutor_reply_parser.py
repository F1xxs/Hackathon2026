import json
import re


class TutorReplyParser:
    def parse(self, content: object) -> dict:
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Empty tutor answer")
        text = content.strip()
        if "<tool_call" in text.lower():
            raise ValueError("Unexecuted tool markup in tutor answer")
        fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n```", text, flags=re.DOTALL | re.IGNORECASE)
        candidate = fenced.group(1).strip() if fenced else text
        try:
            result = json.loads(candidate)
        except json.JSONDecodeError:
            if candidate.startswith(("{", "[")) or text.lower().startswith("```json"):
                raise
            return {
                "content": text,
                "questions": [],
                "teacher_question_ids": [],
            }
        if not isinstance(result, dict):
            raise ValueError("Expected a structured tutor answer or plain text")
        answer = result.get("content")
        if isinstance(answer, str) and "<tool_call" in answer.lower():
            raise ValueError("Unexecuted tool markup in tutor answer")
        return result

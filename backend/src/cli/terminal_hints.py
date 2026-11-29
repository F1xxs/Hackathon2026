import re


def terminal_text(value: object, limit: int) -> str:
    text = re.sub(r"\x1b\][^\x07]*(?:\x07|\x1b\\)", "", str(value))
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    return " ".join("".join(character for character in text if character.isprintable() or character.isspace()).split())[:limit]


def range_text(event: dict) -> str:
    value = event.get("range")
    if not isinstance(value, dict):
        return ""
    start, end = value.get("start_line"), value.get("end_line")
    if not isinstance(start, int) or not isinstance(end, int):
        return ""
    return f":{start}" if start == end else f":{start}-{end}"


async def display_hint(event: dict) -> None:
    path = terminal_text(event.get("path", "project"), 180) + range_text(event)
    if event.get("type") == "tutor_hint":
        print(f"\n[Code hint] {path}: {terminal_text(event.get('message', ''), 500)}", flush=True)
    elif event.get("type") == "clear_hint":
        print(f"\n[Code hint cleared] {path} ({terminal_text(event.get('reason', 'resolved'), 40)})", flush=True)

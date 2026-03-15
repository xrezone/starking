import re
from typing import List

def escape_markdown(text: str, version: int = 2) -> str:
    """Экранирует спецсимволы MarkdownV2."""
    if version == 2:
        # Символы: _ * [ ] ( ) ~ ` > # + - = | { } . !
        escape_chars = r'_*[]()~`>#+-=|{}.!'
        return re.sub(f'([{re.escape(escape_chars)}])', r'\\\1', text)
    else:
        # MarkdownV1
        escape_chars = r'_*`['
        return re.sub(f'([{re.escape(escape_chars)}])', r'\\\1', text)

def safe_split(text: str, max_len: int = 4000, split_by: str = '\n') -> List[str]:
    """Разбивает длинный текст на части, не разрывая слова (если возможно)."""
    lines = text.split(split_by)
    parts = []
    current = ""
    for line in lines:
        if len(current) + len(line) + 1 <= max_len:
            current += (line + split_by)
        else:
            if current:
                parts.append(current)
            # если строка сама длиннее max_len, режем принудительно
            while len(line) > max_len:
                parts.append(line[:max_len])
                line = line[max_len:]
            current = line + split_by
    if current:
        parts.append(current)
    return parts
"""
Генератор HTML-отчётов в современном дизайне.
Содержит визуализацию вероятностей (прогресс-бары) и извлечённый итог (пункт 4) на первой странице.
Вторая страница — полный ответ нейросети с центрированием.
"""

import re
from datetime import datetime
from typing import Dict, Any, Optional, Tuple, List


def extract_probabilities(text: str, team1: str, team2: str) -> Tuple[Optional[int], Optional[int]]:
    """Извлекает вероятности победы для двух команд."""
    prob1, prob2 = None, None
    patterns1 = [
        rf"{re.escape(team1)}[^0-9]*?(\d+)%",
        rf"Победа[^\d]*?{re.escape(team1)}[^\d]*?(\d+)%",
        rf"вероятность[^\d]*?{re.escape(team1)}[^\d]*?(\d+)%",
    ]
    for pattern in patterns1:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            prob1 = int(match.group(1))
            break

    patterns2 = [
        rf"{re.escape(team2)}[^0-9]*?(\d+)%",
        rf"Победа[^\d]*?{re.escape(team2)}[^\d]*?(\d+)%",
        rf"вероятность[^\d]*?{re.escape(team2)}[^\d]*?(\d+)%",
    ]
    for pattern in patterns2:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            prob2 = int(match.group(1))
            break
    return prob1, prob2


def extract_favorite_matches(text: str) -> List[Tuple[str, int, str, int]]:
    """Извлекает список матчей из ответа нейросети для поиска фаворитов."""
    matches = []
    # Шаблон: "Команда1 X% – Команда2 Y%" или с пробелами
    pattern = r'([А-Яа-яA-Za-z\s]+?)\s*(\d+)%\s*[–\-:vsVS]\s*([А-Яа-яA-Za-z\s]+?)\s*(\d+)%'
    for match in re.finditer(pattern, text, re.IGNORECASE):
        team1 = match.group(1).strip()
        prob1 = int(match.group(2))
        team2 = match.group(3).strip()
        prob2 = int(match.group(4))
        matches.append((team1, prob1, team2, prob2))
    if not matches:
        pattern2 = r'([А-Яа-яA-Za-z\s]+?)\s*\((\d+)%\)\s*[–\-]\s*([А-Яа-яA-Za-z\s]+?)\s*\((\d+)%\)'
        for match in re.finditer(pattern2, text, re.IGNORECASE):
            team1 = match.group(1).strip()
            prob1 = int(match.group(2))
            team2 = match.group(3).strip()
            prob2 = int(match.group(4))
            matches.append((team1, prob1, team2, prob2))
    return matches


def extract_summary(text: str) -> str:
    """
    Извлекает итоговую часть из ответа нейросети.
    Ищет блоки "ЧАСТЬ 4" или "ИТОГ" и возвращает текст до следующей части или конца.
    """
    # Пробуем найти "ЧАСТЬ 4" или "ИТОГ" с двоеточием или без
    pattern = r'(?:ЧАСТЬ\s*4|ИТОГ)[:\s]*(.*?)(?=\n\s*(?:ЧАСТЬ|\Z))'
    match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""


def get_prob_class(prob: int) -> str:
    """CSS-класс для цвета текста вероятности."""
    if prob >= 65:
        return "high"
    elif prob >= 40:
        return "medium"
    else:
        return "low"


def get_prob_color(prob: int) -> str:
    """HEX-цвет для прогресс-бара."""
    if prob >= 65:
        return "#2ecc71"  # зелёный
    elif prob >= 40:
        return "#f1c40f"  # жёлтый
    else:
        return "#e74c3c"  # красный


def get_prob_emoji(prob: int) -> str:
    """Эмодзи для процента."""
    if prob >= 65:
        return "🟢"
    elif prob >= 40:
        return "🟡"
    else:
        return "🔴"


def create_team_card(team_name: str, prob: Optional[int], side: str) -> str:
    """
    Генерирует карточку команды с визуальным индикатором вероятности.
    side: 'left' или 'right' для определения цвета границы.
    """
    prob_value = prob if prob is not None else 0
    prob_class = get_prob_class(prob_value) if prob is not None else "unknown"
    prob_color = get_prob_color(prob_value) if prob is not None else "#95a5a6"
    prob_display = f"{prob}%" if prob is not None else "—%"
    emoji = get_prob_emoji(prob_value) if prob is not None else "⚪"
    indicator_style = f"width: {prob_value}%; background-color: {prob_color};"

    return f"""
    <div class="team-card {side}">
        <div class="team-name">{team_name.upper()}</div>
        <div class="prob-value {prob_class}">{emoji} {prob_display}</div>
        <div class="progress-bar-container">
            <div class="progress-bar" style="{indicator_style}"></div>
        </div>
    </div>
    """


def create_html_report(response: str, match_data: Dict[str, Any]) -> str:
    """
    Генерирует современный HTML-отчёт с визуализацией вероятностей и итогом.
    """
    mode = match_data.get("mode", "standard")
    team1 = match_data.get("team1", "Команда 1")
    team2 = match_data.get("team2", "Команда 2")
    league = match_data.get("league", "")
    score1 = match_data.get("score1")
    score2 = match_data.get("score2")
    date = match_data.get("date", "")
    now = datetime.now().strftime("%d.%m.%Y %H:%M")

    # Очистка ответа от опасных тегов (но оставляем таблицы и базовое форматирование)
    response_clean = re.sub(r'<script.*?>.*?</script>', '', response, flags=re.DOTALL)
    response_clean = re.sub(r'<iframe.*?>.*?</iframe>', '', response_clean, flags=re.DOTALL)

    # Извлечение итога
    summary = extract_summary(response)

    # Генерация содержимого страницы с матчами
    matches_html = ""
    summary_html = ""

    if mode == "standard":
        prob1, prob2 = extract_probabilities(response, team1, team2)
        matches_html = f"""
        <div class="matchup-duo">
            {create_team_card(team1, prob1, "left")}
            <div class="vs">VS</div>
            {create_team_card(team2, prob2, "right")}
        </div>
        """
        if summary:
            summary_html = f'<div class="summary-box">{summary}</div>'
    else:  # favorite
        matches = extract_favorite_matches(response)
        if matches:
            for t1, p1, t2, p2 in matches:
                matches_html += f"""
                <div class="matchup-duo">
                    {create_team_card(t1, p1, "left")}
                    <div class="vs">VS</div>
                    {create_team_card(t2, p2, "right")}
                </div>
                """
            if summary:
                summary_html = f'<div class="summary-box">{summary}</div>'
        else:
            matches_html = f"""
            <div class="info-message">
                <div class="info-icon">📅</div>
                <div class="info-text">Анализ фаворитов на {date if date else 'указанную дату'}</div>
                <div class="info-subtext">Множество матчей анализируется. Полный ответ — ниже.</div>
            </div>
            """
            summary_html = ""

    # HTML-шаблон с улучшенным дизайном
    html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>StatKing · Современный анализ</title>
    <link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700&display=swap" rel="stylesheet">
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}

        body {{
            background: linear-gradient(145deg, #f8faff 0%, #f0f4fa 100%);
            font-family: 'Montserrat', sans-serif;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }}

        .app {{
            max-width: 1400px;
            width: 100%;
            background: rgba(255,255,255,0.9);
            backdrop-filter: blur(10px);
            border-radius: 50px;
            box-shadow: 0 30px 60px rgba(0,0,0,0.1), 0 0 0 1px rgba(255,255,255,0.5) inset;
            padding: 40px;
        }}

        /* Заголовок */
        .header {{
            text-align: center;
            margin-bottom: 50px;
            position: relative;
        }}
        .header h1 {{
            font-size: 4rem;
            font-weight: 700;
            background: linear-gradient(135deg, #0066ff, #ff3366);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            display: inline-block;
            letter-spacing: 2px;
        }}
        .header .sub {{
            font-size: 1.2rem;
            color: #666;
            margin-top: 10px;
        }}
        .header::after {{
            content: '';
            display: block;
            width: 200px;
            height: 4px;
            background: linear-gradient(90deg, #0066ff, #ff3366);
            margin: 20px auto 0;
            border-radius: 2px;
        }}

        /* Страницы */
        .page {{
            transition: opacity 0.4s ease;
        }}
        .page.hidden {{
            display: none;
        }}

        /* Карточки команд */
        .matchup-duo {{
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 40px;
            margin-bottom: 40px;
            flex-wrap: wrap;
        }}

        .team-card {{
            flex: 1 1 300px;
            max-width: 400px;
            background: white;
            border-radius: 30px;
            padding: 30px 20px;
            box-shadow: 0 15px 30px rgba(0,0,0,0.1);
            transition: transform 0.2s;
            border: 4px solid;
        }}
        .team-card:hover {{
            transform: translateY(-5px);
        }}
        .team-card.left {{
            border-color: #0066ff;
            background: #f0f8ff;
        }}
        .team-card.right {{
            border-color: #ff3366;
            background: #fff0f0;
        }}

        .team-name {{
            font-size: 2rem;
            font-weight: 700;
            text-align: center;
            margin-bottom: 15px;
        }}

        .prob-value {{
            font-size: 2rem;
            font-weight: 800;
            text-align: center;
            margin-bottom: 20px;
        }}
        .prob-value.high {{ color: #2ecc71; }}
        .prob-value.medium {{ color: #f1c40f; }}
        .prob-value.low {{ color: #e74c3c; }}
        .prob-value.unknown {{ color: #95a5a6; }}

        .progress-bar-container {{
            width: 100%;
            height: 20px;
            background: #ecf0f1;
            border-radius: 10px;
            overflow: hidden;
        }}
        .progress-bar {{
            height: 100%;
            width: 0%;
            transition: width 1s ease;
        }}

        .vs {{
            font-size: 3rem;
            font-weight: 700;
            background: linear-gradient(145deg, #0066ff, #ff3366);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}

        /* Блок итога */
        .summary-box {{
            background: white;
            border-radius: 30px;
            padding: 30px;
            margin: 20px 0 40px;
            box-shadow: 0 10px 20px rgba(0,0,0,0.05);
            border-left: 8px solid #ff3366;
            font-size: 1.3rem;
            line-height: 1.6;
            color: #333;
            white-space: pre-wrap;
            word-wrap: break-word;
        }}

        /* Информационное сообщение */
        .info-message {{
            text-align: center;
            padding: 50px;
            background: white;
            border-radius: 30px;
            border: 2px dashed #0066ff;
        }}
        .info-icon {{
            font-size: 4rem;
            margin-bottom: 20px;
        }}
        .info-text {{
            font-size: 2rem;
            font-weight: 600;
            color: #222;
            margin-bottom: 10px;
        }}
        .info-subtext {{
            font-size: 1.2rem;
            color: #666;
        }}

        /* Страница с анализом */
        .text-page {{
            display: flex;
            flex-direction: column;
            align-items: center;
        }}
        .text-label {{
            font-size: 2.5rem;
            font-weight: 700;
            background: linear-gradient(135deg, #0066ff, #ff3366);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 30px;
        }}
        .ai-output {{
            width: 100%;
            max-width: 1000px;
            background: white;
            border-radius: 30px;
            padding: 40px;
            box-shadow: 0 20px 40px rgba(0,0,0,0.05);
            font-size: 1.3rem;
            line-height: 1.8;
            color: #333;
            white-space: pre-wrap;
            word-wrap: break-word;
            margin-bottom: 40px;
            text-align: center;  /* Центрирование текста */
        }}
        .ai-output table {{
            margin: 20px auto;  /* Центрирование таблиц */
            border-collapse: collapse;
        }}
        .ai-output td, .ai-output th {{
            border: 1px solid #ddd;
            padding: 8px;
        }}

        /* Кнопка внизу */
        .footer-btn {{
            display: flex;
            justify-content: center;
            margin-top: 40px;
        }}
        .action-btn {{
            background: linear-gradient(135deg, #0066ff, #ff3366);
            border: none;
            color: white;
            font-size: 1.8rem;
            font-weight: 600;
            padding: 20px 60px;
            border-radius: 60px;
            cursor: pointer;
            box-shadow: 0 15px 30px rgba(0,102,255,0.3);
            transition: transform 0.2s, box-shadow 0.2s;
            display: flex;
            align-items: center;
            gap: 15px;
        }}
        .action-btn:hover {{
            transform: scale(1.05);
            box-shadow: 0 20px 40px rgba(0,102,255,0.4);
        }}
        .action-btn i {{
            font-size: 2rem;
        }}

        /* Адаптивность */
        @media (max-width: 700px) {{
            .header h1 {{ font-size: 3rem; }}
            .matchup-duo {{ gap: 20px; }}
            .team-card {{ max-width: 100%; }}
            .vs {{ font-size: 2.5rem; }}
        }}
    </style>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0-beta3/css/all.min.css">
</head>
<body>
    <div class="app">
        <div class="header">
            <h1>StatKing</h1>
            <div class="sub">AI-powered football analysis</div>
        </div>

        <!-- Страница с матчами -->
        <div id="pageTeams" class="page">
            <div class="teams-container">
                {matches_html}
                {summary_html}
            </div>
            <div class="footer-btn">
                <button class="action-btn" id="showAnalysisBtn">
                    <i class="fas fa-chart-line"></i> Детальный анализ
                </button>
            </div>
        </div>

        <!-- Страница с ответом нейросети -->
        <div id="pageText" class="page hidden">
            <div class="text-page">
                <div class="text-label">Анализ нейросети</div>
                <div class="ai-output">{response_clean}</div>
                <div class="footer-btn">
                    <button class="action-btn" id="showMatchesBtn">
                        <i class="fas fa-futbol"></i> К матчам
                    </button>
                </div>
            </div>
        </div>
    </div>

    <script>
        (function() {{
            const showAnalysisBtn = document.getElementById('showAnalysisBtn');
            const showMatchesBtn = document.getElementById('showMatchesBtn');
            const teamsPage = document.getElementById('pageTeams');
            const textPage = document.getElementById('pageText');

            showAnalysisBtn.addEventListener('click', function() {{
                teamsPage.classList.add('hidden');
                textPage.classList.remove('hidden');
            }});

            showMatchesBtn.addEventListener('click', function() {{
                textPage.classList.add('hidden');
                teamsPage.classList.remove('hidden');
            }});
        }})();
    </script>
</body>
</html>"""
    return html
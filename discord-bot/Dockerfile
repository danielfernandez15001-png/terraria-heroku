FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py wld_parser.py wiki_data.py sprite_renderer.py game_guides.py wiki_index.json ./

CMD ["python", "bot.py"]

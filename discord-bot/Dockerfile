FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py wld_parser.py wiki_data.py ./

CMD ["python", "bot.py"]

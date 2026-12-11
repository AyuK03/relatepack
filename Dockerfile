FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt pyproject.toml README.md ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY data/eng_vault.rl ./data/eng_vault.rl
RUN pip install --no-cache-dir --no-deps -e .

EXPOSE 8000

CMD ["relatepack", "serve", "--store", "data/eng_vault.rl", "--host", "0.0.0.0", "--port", "8000"]

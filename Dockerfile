FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt pyreadr requests
COPY . .
ENV HOST=0.0.0.0 NO_BROWSER=1
EXPOSE 8000
# Revisión por línea de comandos:  docker run -v $PWD/papers:/app/papers -v $PWD/outputs:/app/outputs paperaudit
# Interfaz web:                    docker run -p 8000:8000 -v $PWD/papers:/app/papers paperaudit python server.py
CMD ["python", "run.py", "papers"]

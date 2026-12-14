FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY project.yaml ./
COPY clients/ clients/
COPY bullion/ bullion/
ENTRYPOINT ["python", "-m", "bullion.run"]

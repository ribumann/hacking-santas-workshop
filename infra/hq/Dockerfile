FROM python:3.12-slim
WORKDIR /job
ARG PIP_INDEX_URL
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY plan.py job.py ./
USER 65532:65532
CMD ["python", "-u", "job.py"]

FROM python:3.13-slim

WORKDIR /app

RUN pip install --no-cache-dir pandas scikit-learn pg8000

COPY main.py /app/main.py

CMD ["python", "main.py"]
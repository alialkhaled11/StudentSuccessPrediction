FROM python:3.13-slim

WORKDIR /app

RUN pip install --no-cache-dir pandas scikit-learn pg8000 flask

COPY . /app

EXPOSE 5000

CMD ["python", "main.py"]

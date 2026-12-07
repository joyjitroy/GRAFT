FROM mlops-base:1
WORKDIR /app
COPY app.py /app/app.py
COPY model.onnx /app/model.onnx
COPY model.json /app/model.json
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "warning"]

FROM python:3.12-slim
WORKDIR /app
COPY app/ app/
COPY tests/ tests/
COPY contracts/ contracts/
COPY build/ build/
COPY README.md .
# Default: run the offline end-to-end demo. Override with e.g.
#   docker run <image> python3 app/aevum_pay.py live
CMD ["python3", "app/aevum_pay.py", "demo"]

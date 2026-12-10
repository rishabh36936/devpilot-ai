# Free UI Space (Hugging Face): Streamlit only, no backend/AI dependencies.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY frontend/requirements.txt ./frontend/requirements.txt
RUN pip install -r frontend/requirements.txt
COPY frontend ./frontend
COPY scripts/start_frontend.sh ./scripts/start_frontend.sh
COPY .streamlit/config.toml ./.streamlit/config.toml
RUN useradd -m -u 1000 app && chown -R app /app
USER app
ENV PORT=7860 FRONTEND_AUTH_MODE=oidc
EXPOSE 7860
CMD ["bash", "scripts/start_frontend.sh"]

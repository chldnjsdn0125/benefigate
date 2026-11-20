# Hugging Face Spaces (Docker) 배포용 이미지
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Spaces는 UID 1000 사용자로 실행하는 것을 권장
RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=user app ./app
COPY --chown=user static ./static
COPY --chown=user data ./data

USER user
EXPOSE 7860

# 키·설정은 이미지에 넣지 않고 Space의 Settings > Variables and secrets 로 주입한다
# --proxy-headers: Spaces 앞단 프록시가 붙여주는 https 정보를 믿어서 올바른 주소를 만든다
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860", "--proxy-headers", "--forwarded-allow-ips", "*"]

# ============================================================
# Stage 1: 构建 Vue 3 + Tailwind CSS (/v2) 静态产物（不进入生产镜像）
# ============================================================
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ============================================================
# Stage 2: 生产运行镜像（Python 3.12 + Chromium，无 Node 运行时负担）
# ============================================================
FROM python:3.12-slim-bookworm

LABEL maintainer="TomisatoNao" \
      description="乃木坂46 / 樱坂46 / 日向坂46 Message、官方博客与社交媒体动态监控推送机器人"

# 设置工作目录与系统环境变量
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai \
    DEBIAN_FRONTEND=noninteractive \
    WEB_ADMIN_HOST=0.0.0.0

# 安装运行时系统依赖：ffmpeg (视频压制/转码/直播录制)、ca-certificates (HTTPS)、tzdata (时区)、curl (健康检查)、中日文字体 (博客长图渲染)
# Playwright 自带的 Node 需要 libatomic.so.1 才能启动并安装 Chromium。
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    ca-certificates \
    tzdata \
    curl \
    libatomic1 \
    fonts-noto-cjk \
    fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

# 先独立安装 Playwright 与 Chromium 浏览器层，使后续增删 requirements.txt 依赖时不击穿 200MB 浏览器缓存层
RUN pip install --no-cache-dir "playwright>=1.40.0,<2.0.0" && \
    playwright install --with-deps chromium

# 安装其余 Python 依赖（与浏览器层解耦，依赖微调可秒级复用上层 Chromium 缓存）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 安装轻量级 init 进程 tini 作为 PID 1，自动回收 Chromium 等孙进程退出后的僵尸条目（Z）
RUN apt-get update && apt-get install -y --no-install-recommends tini && rm -rf /var/lib/apt/lists/*

# 预置离线 GeoIP 数据库到 /app/assets/geoip（位于 VOLUME /app/data 之外，缺失时运行期优雅降级）
RUN mkdir -p /app/assets/geoip && \
    (curl -fsSL https://raw.githubusercontent.com/lionsoul2014/ip2region/master/data/ip2region_v4.xdb -o /app/assets/geoip/ip2region_v4.xdb || true) && \
    (curl -fsSL https://raw.githubusercontent.com/P3TERX/GeoLite.mmdb/download/GeoLite2-Country.mmdb -o /app/assets/geoip/GeoLite2-Country.mmdb || curl -fsSL https://github.com/Loyalsoldier/geoip/releases/latest/download/Country.mmdb -o /app/assets/geoip/GeoLite2-Country.mmdb || true)

# 注入版本与构建元数据（放在依赖安装之后，确保基础环境与浏览器层 100% 缓存命中，日常代码更新仅拉取 1~2MB 源码层）
ARG APP_VERSION=dev
ARG APP_GIT_SHA=unknown
ARG APP_BUILD_TIME=unknown
ENV APP_VERSION=${APP_VERSION} \
    APP_GIT_SHA=${APP_GIT_SHA} \
    APP_BUILD_TIME=${APP_BUILD_TIME}

# 复制应用源码、配置模板与启动脚本
COPY main.py .
COPY entrypoint.sh .
COPY config/config.example.json config/config.schema.json ./config/
COPY src/ ./src/
COPY --from=frontend-builder /build/src/webui_static/dist ./src/webui_static/dist
COPY tools/ ./tools/
COPY docs/spa-theme-development-guidelines.md ./docs/spa-theme-development-guidelines.md
COPY config/config.example.json ./config.example.json.default

# 赋予执行权限并创建数据与日志目录
RUN chmod +x entrypoint.sh && \
    mkdir -p data logs

# 暴露 WebUI 与可选 NapCat 入站事件端口
EXPOSE 46046 46047

# 声明持久化目录
VOLUME ["/app/config", "/app/data", "/app/logs"]

# 容器健康检查
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -fsS http://127.0.0.1:46046/api/health/status || exit 1

# 启动入口
ENTRYPOINT ["/usr/bin/tini", "--", "./entrypoint.sh"]
CMD ["python", "main.py"]

# Image-level compatibility capability for safe rollback-floor checks.
LABEL io.github.tomisatonao.delivery-reader-epoch="1" \
      io.github.tomisatonao.delivery-writer-epoch="1"

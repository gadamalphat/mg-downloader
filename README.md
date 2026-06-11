# MGTV Downloader — 芒果TV视频下载器

基于 yt-dlp 的芒果TV (mgtv.com) 视频下载工具，支持 VIP 内容下载、批量剧集下载、定时任务。

## 功能

- 支持芒果TV单集视频、专辑/系列、短视频下载
- **VIP会员内容下载**（需提供登录Cookie）
- 多种清晰度选择：1080P蓝光 / 720P超清 / 480P高清
- 批量剧集选择与下载
- 定时任务（Cron表达式）
- Web管理界面
- Cookie管理：上传cookies.txt / 浏览器同步 / 专用登录窗口

## 技术栈

- **后端**: FastAPI + yt-dlp + APScheduler + SQLite
- **前端**: Vue 3 + Element Plus + Vite

## 快速开始

### 环境要求

- Python 3.9+
- Node.js 18+
- ffmpeg（可选，用于更好的格式兼容）

### 一键启动 (Windows)

```powershell
.\start-all.ps1
```

该脚本会自动安装依赖并启动后端（端口8000）和前端（端口3000）。

### 手动启动

**后端:**
```bash
cd backend
pip install -r requirements.txt
python main.py
```

**前端:**
```bash
cd frontend
npm install
npm run dev
```

浏览器打开 `http://localhost:3000`

## VIP下载配置

芒果TV的VIP视频下载需要提供登录Cookie。支持三种方式：

### 方式1: 浏览器扩展导出（推荐）

1. Chrome安装 "Get cookies.txt LOCALLY" 扩展
2. 浏览器登录 https://www.mgtv.com VIP账号
3. 点击扩展 → Export Current Site → 得到 cookies.txt
4. 在设置页面上传 cookies.txt

### 方式2: 浏览器同步

设置页 → 选择浏览器 → 点击同步

### 方式3: 专用登录窗口

设置页 → 打开专用登录窗口 → 在窗口内登录芒果TV → 一键同步登录态

## 注意事项

- **DRM限制**: 部分标注"蓝光4K"或"杜比视界"的VIP内容使用Widevine L1加密，暂不支持下载
- Cookie有效期通常为24-72小时，失效后需重新获取
- 芒果TV对非中国大陆IP有地区限制

## 项目结构

```
mg-downloader/
├── backend/
│   ├── main.py              # FastAPI入口
│   ├── requirements.txt     # Python依赖
│   └── core/
│       ├── downloader.py    # 下载引擎
│       ├── scheduler.py     # 任务调度
│       ├── database.py      # 数据库
│       ├── browser_sync.py  # 浏览器Cookie同步
│       └── cdp_cookie_helper.mjs  # CDP脚本
├── frontend/
│   └── src/
│       └── views/           # Vue页面组件
└── start-all.ps1            # 一键启动
```

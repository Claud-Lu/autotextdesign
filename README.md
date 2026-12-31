# 书法字体制作器

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Online Demo](https://img.shields.io/badge/在线体验-font.chathappy.cn-B8433A)](https://font.chathappy.cn)

把手写或书法单字图片自动去噪、裁剪和矢量化，一键生成可安装的 TTF 字体。无需注册，服务器不保存项目数据。

**在线体验：<https://font.chathappy.cn>**

## 为什么做这个工具

手写体 OCR 很难稳定识别，复杂的自动切割也不一定符合真实素材。这个项目采用更可靠的流程：

> 用户负责确认汉字，程序负责图像处理和字体生成。

保持人工可控，也不引入账号、数据库或云端项目存储。

## 功能

- **批量上传**：支持拖拽、多选和粘贴 PNG、JPG、WebP、BMP 图片。大图和弱网下按顺序上传，可查看传输进度。
- **文件名识别**：`永.png` 会自动预填为“永”，可一键批量收录。
- **四种预处理方式**：自动判断、扫描稿、手机拍照、纹理纸张。
- **实时预览**：自定义字体与系统楷体并排对照。
- **本地自动保存**：使用 IndexedDB 保存进度，刷新后自动恢复。
- **无损项目备份**：导出、导入 `.atd.json` 项目文件。
- **继续编辑 TTF**：可导入已有 TTF 字体，提取其中的中文字符继续制作。
- **一键导出**：生成标准 TTF 文件，可直接安装到系统。

## 使用流程

1. 将单字图片命名为对应汉字，例如 `永.png`、`和.jpg`。
2. 批量拖入页面，等待处理进度完成。
3. 点击“按文件名全部收录”，重复字或未识别项单独确认。
4. 在预览区检查字体效果。
5. 下载 TTF，并导出 `.atd.json` 项目文件作为无损备份。

> 项目进度只保存在当前浏览器。清理浏览器数据或更换设备前，请先导出项目文件。

## 上传与字形质量

单张图片上限仍为 10 MB。浏览器对至少 64 KiB 的文件尝试 gzip 无损传输，仅在节省至少 5% 时使用。压缩过程不解码、缩放或重绘图片，服务端先校验并还原原始文件，再执行选定的处理方式。压缩收益不足或浏览器不支持时直接传原图。拍照得到的 JPEG 通常已经压缩，实际节省量取决于内容。

大图（至少 512 KiB）、省流模式、慢速连接及近期出现慢传或超时的连接一次处理一张，其余情况下最多同时处理两张。传输停滞或临时网关超时会自动重试一次。图片内容、格式和大小校验失败不会自动重试。上传进度表示浏览器发出数据的进度，中间的网关仍可能在转发。

`POST /api/preprocess` 的 multipart 字段 `transport` 默认是 `identity`，也可以是 `gzip`。上传体和还原后的文件都受原大小上限约束。响应的 `Server-Timing` 区分排队和处理时间。可选的错误监控启用后，会记录浏览器上传、排队和处理耗时，不发送文件名和图片内容。

## 图片处理方式

| 方式 | 适用素材 |
|---|---|
| 自动判断 | 不确定素材类型时优先尝试 |
| 扫描稿 | 白底、背景干净的扫描图片 |
| 手机拍照 | 光照不均或带轻微纸张背景 |
| 纹理纸张 | 噪点、纸纹较明显的图片 |

自动判断和扫描稿模式在常规处理未找到墨迹时，会尝试保留原图中连续的细笔画。请在收录前核对预览，尤其注意笔画是否完整、间隙是否清晰。

处理失败时，上传区会保留文件名、原因和建议。可以切换处理模式后单独重试，或换一张裁去多余留白、对比度较高的单字图片。成功的图片无需重新上传。失败列表仅在当前页面保留，刷新、清空或替换项目后需要重新选图。

## 本地运行

需要 Python 3.11 或更高版本。

```bash
git clone https://github.com/Claud-Lu/autotextdesign.git
cd autotextdesign

python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

打开 <http://127.0.0.1:8000>。

## 开发与测试

```bash
python -m pip install -r requirements-dev.txt
ruff check .
pytest
```

## 桌面版

推送 `v*` 标签后，GitHub Actions 会生成以下安装包并发布到
[Releases](https://github.com/Claud-Lu/autotextdesign/releases)：

- macOS Apple Silicon
- macOS Intel
- Windows x86_64

本地 macOS 打包：

```bash
./build.sh
```

## 技术架构

- 后端：FastAPI、Pillow、NumPy、SciPy、scikit-image
- 字体：fontTools
- 前端：原生 HTML、CSS、JavaScript
- 本地存储：IndexedDB
- 桌面封装：pywebview、PyInstaller

后端保持无状态，只负责图片预处理、字体预览、TTF 导入和生成。公开 API 对上传体积、图片像素、字形总量、请求频率和 CPU 并发设置了边界。

## 隐私

- 不需要注册或登录。
- 服务端不保存上传图片、项目文件或生成字体。
- 项目自动保存仅发生在用户自己的浏览器中。
- 默认不加载错误监控或访问统计脚本；仅由部署者显式开启，并在页面“隐私与数据使用”区域显示当前状态和采集范围。
- 可选诊断与统计数据会保存到部署者配置的系统中；服务器/CDN 的基础访问日志独立于应用的可选统计。部署者应按自己的实际服务说明保存期限和数据管理方式。

## 参与贡献

欢迎提交 Issue 和 Pull Request。开发约定见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

[MIT](LICENSE) © Claud-Lu

## 可选监控与访问统计

两项功能相互独立，公开源码和桌面版默认都不加载其脚本、不初始化 SDK、不发送其事件。只配置项目标识不会开启监控。真实服务地址、项目标识和凭据由部署环境提供，不写入公开源码。

| 环境变量 | 默认值 / 用途 |
| --- | --- |
| `HEALTHGUARD_ENABLED` | `false`；仅显式设置 `true` 时允许开启 |
| `HEALTHGUARD_APP_KEY` | 空；部署者自己的浏览器采集项目标识，不是管理 Token |
| `HEALTHGUARD_RELEASE` | 应用版本 |
| `HEALTHGUARD_BUILD_RELEASE` | 空；部署 Git 提交号 |
| `OPS_ANALYTICS_ENABLED` | `false`；仅显式设置 `true` 时允许开启 |
| `OPS_ANALYTICS_SCRIPT_URL` | 空；部署者选用的兼容运营 SDK 地址 |
| `OPS_ANALYTICS_ENDPOINT` | 空；该 SDK 的事件接收地址 |
| `OPS_ANALYTICS_PROJECT` | 空；部署者的统计项目标识 |

访问统计必须同时配置开关、脚本地址、接收地址和项目标识，否则不加载。地址仅接受无账号密码、无查询参数的 HTTPS 地址或本站相对路径；无效配置按关闭处理。当前适配的统计 SDK 使用 `data-project`、`data-endpoint` 属性，部署者应核对所用服务的协议及来源权限。

HealthGuard Web SDK 固定为 0.4.0 并随站点自托管。当前页面只使用 `createHealthGuardClient`。`tools/healthguard-entry.js` 只导出这个函数，因此生成的脚本与包含 Vue 错误处理器等其他导出的同版本构建可以不同。核验时使用仓库锁定的依赖执行 `npm run build:monitoring`，将生成的 `app/static/vendor/healthguard-web-0.4.0.js` 与本站发布文件比较。

浏览器只向本站 `/api/healthguard/events/batch` 上报；部署方须将该精确路径代理到自己的 Collector `/api/events/batch`，仅允许 POST、限制请求体，并移除 Cookie、Authorization 和 Origin。不要代理管理或登录接口。

`/api/monitoring-config.js` 仅返回公开采集配置，不返回管理密码或 Token；未开启时不返回项目标识。HTML 和配置禁止缓存，防止关闭功能后继续下发旧的开启状态。HTML 同时设置 `no-transform`，要求兼容的 CDN 不额外注入统计脚本；部署者仍须检查自身 CDN、网关和插件的配置。

页面展示真实生效状态和各项功能的数据用途。监控包括浏览器异常、请求诊断、脱敏操作线索，以及页面已捕获的处理失败；访问统计包括访问、性能、操作事件及脚本错误。两者均不主动附加上传图片、字形内容、项目 JSON 或输入文本。跨域错误被浏览器隐藏的堆栈仍不可还原，点击事件不等于操作成功。

重新构建监控资源（仅开发机需要 Node.js）：

```bash
npm ci
npm run build:monitoring
```

部署使用已提交的 `app/static/vendor/` 文件，不需要在生产服务器安装 Node.js。上游仓库的许可证副本见 `app/static/vendor/HEALTHGUARD-LICENSE.txt`；发布包元数据声明为 MIT，上游仓库 LICENSE 为 Apache-2.0，两者均按实际来源保留记录。

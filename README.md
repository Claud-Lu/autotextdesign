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

默认后端无状态，负责图片预处理、字体预览、TTF 导入和生成。公开 API 对上传体积、图片像素、字形总量、请求频率和 CPU 并发设置了边界。

## 隐私

- 不需要注册或登录。
- 常规制字不保存上传图片、项目文件或生成字体。如部署者开放问题反馈，只有在你单独确认时才会保存该张问题样本，7 天内自动删除。
- 项目自动保存仅发生在用户自己的浏览器中。
- 默认不加载错误监控或访问统计脚本；仅由部署者显式开启，并在页面“隐私与数据使用”区域显示当前状态和采集范围。
- 可选诊断与统计数据会保存到部署者配置的系统中；服务器/CDN 的基础访问日志独立于应用的可选统计。部署者应按自己的实际服务说明保存期限和数据管理方式。

## 可选的墨迹诊断与问题样本

两项功能只处理“未检测到有效墨迹”，可以分别启用。默认全部关闭，不需要数据库服务或额外依赖。每个部署独立运行，数据不发送给项目作者。启用后请核对上传区及隐私说明。

- 在项目目录与所有静态目录之外准备专用私有目录，仅服务账号可访问（权限 0700）。将绝对路径放入环境变量 `FONT_FEEDBACK_DIR`，仅存放本服务的 `ink.sqlite3` 及其临时文件。使用受保护的本地卷，排除备份、同步和快照。禁止记录请求体或样本回执，也不要将用户样本附在 Issue 中。
- 设置 `FONT_INK_STATS=true` 汇总按 UTC 日、版本、处理方式和失败环节分组的计数，不关联访客。尺寸按 256、512、1024、2048、4096 像素分段，透明及半透明像素占比按 0、20%、80%、99% 分段，灰度极差按 0、5、20、80、160 分段。估计前景占比以偏离最常见灰度超过 5 级的像素计算，按 0、0.1%、1%、10%、50% 分段。各档从 0 开始，含上界。统计最多保留 7 天。
- 启用 `FONT_INK_SAMPLES=true` 还需要将独立随机生成的 32 字节密钥以 64 位小写十六进制放入私有环境变量 `FONT_FEEDBACK_KEY`。所有进程共用密钥，不写入源码、前端或日志。失败回执有效 30 分钟，绑定单张失败图片。用户确认后，浏览器以无文件名的二进制请求重新提交该图。服务端校正方向，清除元数据，仅保存像素重编码的 PNG、随机编号、版本、模式、失败环节和到期时间。图像本身可能包含隐私，请勿提交签名、证件或无权分享的作品。
- 每个回执最多保存一次，重复提交不顺延。单张 PNG 上限 32 MiB，合计限 250 张、256 MiB（另预留数据库和日志空间）。达到上限后拒收新样本，制字可继续。用户可以拒绝、重试或换图。
- 到期按首次提交后 7 天计算。服务启动时和每 30 秒清理一次，最多提前 60 秒，到期即无法通过复查工具读取。请在同一私有环境下独立定时执行 `python -m app.feedback purge`，防止停服时漏删。主机离线期间无法物理清除，恢复时优先清理。停用收集后仍需保留目录配置和定时清理，直到旧数据清空。
- 仅在可信服务器终端执行 `python -m app.feedback stats` 和 `python -m app.feedback list` 查看诊断和未过期样本。使用 `python -m app.feedback review 样本编号` 将 PNG 输出管道连接到可信的内存查看器。左侧是提交图，右侧对比当前四种处理方式，顶部标注原失败版本和环节。不要另存或转发。官网不提供样本查询接口。

## 参与贡献

欢迎提交 Issue 和 Pull Request。开发约定见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

[MIT](LICENSE) © Claud-Lu

## 可选监控与访问统计

两项功能相互独立，公开源码和桌面版默认都不加载其脚本、不初始化 SDK、不发送其事件。只配置项目标识不会开启监控。真实服务地址、项目标识和凭据由部署环境提供，不写入公开源码。

| 环境变量 | 默认值 / 用途 |
| --- | --- |
| `HEALTHGUARD_ENABLED` | `false`；仅显式设置 `true` 时允许开启 |
| `HEALTHGUARD_APP_KEY` | 空；仅服务器使用的项目标识 |
| `HEALTHGUARD_SITE_ORIGIN` | 空；本站精准 HTTPS 来源（含非默认端口，不带路径或尾斜线） |
| `HEALTHGUARD_COLLECTOR_PORT` | 空；服务器回环地址上接收服务的端口 |
| `HEALTHGUARD_INGEST_KEY` | 默认不设置；受保护项目使用的独立上报密钥，仅保存在服务器，32 字节随机数编码为 64 位小写十六进制文本 |
| `HEALTHGUARD_RELEASE` | 应用版本 |
| `HEALTHGUARD_BUILD_RELEASE` | 空；部署 Git 提交号 |
| `OPS_ANALYTICS_ENABLED` | `false`；仅显式设置 `true` 时允许开启 |
| `OPS_ANALYTICS_SCRIPT_URL` | 空；部署者选用的兼容运营 SDK 地址 |
| `OPS_ANALYTICS_ENDPOINT` | 空；该 SDK 的事件接收地址 |
| `OPS_ANALYTICS_PROJECT` | 空；部署者的统计项目标识 |

访问统计必须同时配置开关、脚本地址、接收地址和项目标识，否则不加载。地址仅接受无账号密码、无查询参数的 HTTPS 地址或本站相对路径；无效配置按关闭处理。当前适配的统计 SDK 使用 `data-project`、`data-endpoint` 属性，部署者应核对所用服务的协议及来源权限。

HealthGuard Web SDK 固定为 0.4.0 并随站点自托管。当前页面只使用 `createHealthGuardClient`。`tools/healthguard-entry.js` 只导出这个函数，因此生成的脚本与包含 Vue 错误处理器等其他导出的同版本构建可以不同。核验时使用仓库锁定的依赖执行 `npm run build:monitoring`，将生成的 `app/static/vendor/healthguard-web-0.4.0.js` 与本站发布文件比较。

监控开关、项目标识、站点来源和端口须全部配置才会启用。浏览器只向本站 `/api/healthguard/events/batch` 提交事件。反向代理须将这个路径交给本应用，升级时移除原有直连 Collector 的代理规则。仅信任已知前置代理，覆盖转发地址头，限制请求体、总速率和并发。多进程部署须在网关统一限流。

如接收端支持按项目验证，先在本站服务器配置上报密钥，再给接收端配置该文本的 SHA-256 摘要，保持原有项目标识不变。禁止将上报密钥写入前端、日志或代码仓库。

应用仅接受与本站来源、主机匹配的 JSON 请求，按客户端 IP 每分钟最多 30 批，每批最多 50 条、1 MiB。应用统一写入项目标识，只向本机回环端口的 `/api/events/batch` 转发，不转发浏览器凭据。来源检查可限制跨站浏览器请求，无法证明请求来自真人。请勿公开接收端口。

`/api/monitoring-config.js` 只返回开关、同源路径和版本信息。HTML 和配置禁止缓存，防止关闭功能后继续下发旧的开启状态。HTML 同时设置 `no-transform`，要求兼容的 CDN 不额外注入统计脚本；部署者仍须检查自身 CDN、网关和插件的配置。

页面展示真实生效状态和各项功能的数据用途。监控包括浏览器异常、请求诊断、脱敏操作线索，以及页面已捕获的处理失败；访问统计包括访问、性能、操作事件及脚本错误。两者均不主动附加上传图片、字形内容、项目 JSON 或输入文本。跨域错误被浏览器隐藏的堆栈仍不可还原，点击事件不等于操作成功。

重新构建监控资源（仅开发机需要 Node.js）：

```bash
npm ci
npm run build:monitoring
```

部署使用已提交的 `app/static/vendor/` 文件，不需要在生产服务器安装 Node.js。上游仓库的许可证副本见 `app/static/vendor/HEALTHGUARD-LICENSE.txt`；发布包元数据声明为 MIT，上游仓库 LICENSE 为 Apache-2.0，两者均按实际来源保留记录。

# Changelog

## [Unreleased]

## [1.3.8] - 2027-01-01

- Support an optional, independent ingestion credential on the server-to-server hop. The client cannot select or read it.

## [1.3.7] - 2027-01-01

### Changed

- Keep the optional monitoring project key on the server. Validate site origin and cap batch size and request rate before forwarding Web events.
- Operators must configure the site origin and local collector port and route ingestion through the application. Monitoring remains off by default.

## [1.3.6] - 2027-01-01

### Added

- Optional grouped diagnostics for missing ink and a separate, per-image consent flow. Both features default to off.
- Private, metadata-stripped sample storage with a seven-day limit, bounded capacity, automatic cleanup and a local four-mode comparison tool.
- Updated upload guidance and privacy disclosures. Retrying or declining feedback keeps normal processing available.

## [1.3.5] - 2026-12-31

### Fixed

- Recover broad strokes on transparent backgrounds when grayscale processing yields no ink. Keep holes and margins intact.
- Recover connected hairlines on flat paper if strong denoising or background subtraction removes every stroke. Existing successful results retain their original processing path.

## [1.3.4] - 2026-12-31

### Fixed

- Recover continuous fine strokes from clean scans and automatic mode when standard denoising finds no ink. Check that recovered hairlines survive the smoothing used for font export.
- Keep per-file failure details and recovery actions visible after the upload finishes. Retry individual images or replace them without re-uploading successful files.

### Documentation

- Document the single export used by the self-hosted HealthGuard script and how to verify its build.

## [1.3.3] - 2026-12-24

### Changed

- Send the original image bytes using optional lossless gzip when it saves at least 5%. Validate the stream and limit both packed and unpacked sizes. Preserve the original image format, resolution and orientation.
- Serialize large uploads and slow connections, cap other batches at two, and retry transient failures once. Show transfer and processing stages and record separate timings when monitoring is enabled.
- Skip unused texture analysis outside auto mode. Move PNG encoding into the bounded processing thread pool.

### Verification

- Synthetic grayscale, alpha, BMP, WebP and EXIF-rotated JPEG tests across all four strategies matched the previous pixel data, TrueType outlines and horizontal metrics. Browser tests covered desktop, narrow screens and throttled uploads.

## [1.3.2] - 2026-11-16

### Changed

- Error monitoring and usage analytics now require independent, explicit deployment switches. Default installations do not load either SDK or send telemetry events; no operator analytics endpoint or project is selected in source.
- Render only enabled telemetry scripts and restrict CSP to validated deployment origins. Invalid analytics settings fail closed. HTML and monitoring configuration are not cached; HTML requests no intermediary transformation.
- Add a visible privacy/data-use section with effective monitoring status, data categories and the distinction between font content, telemetry and infrastructure access logs. Remove blanket claims that no server data is retained.

### Verification

- 29 Python tests cover defaults, independent switches, explicit consent by the deployer, invalid URLs, privacy wording, existing API behavior and image/font processing.
- Physical device verification remains separate from desktop and narrow-viewport browser checks.

## [1.3.1] - 2026-11-16

### Added

- Self-hosted HealthGuard Web SDK 0.4.0, pinned dependencies and a reproducible browser bundle build.
- Deployment-only public ingestion configuration; monitoring remains disabled without a project key.
- Automatic browser/HTTP diagnostics and explicit reporting for handled image preprocessing, preview, download, TTF/project import and local persistence failures. Uploaded images, glyph data and input text are not attached.
- Monitoring failure does not interrupt editing. Same-origin ingestion can be forwarded to a separately deployed Collector without exposing its administration routes.

### Verification

- 22 Python tests and lint pass. Browser checks cover handled errors, SDK version, absence of uploaded content in captured events, download recovery and editing with an unavailable SDK.
- Historical opaque script errors are not retroactively resolved by this integration. Physical Android and iOS verification remains separate.

## [1.3.0] - 2026-09-20

### Added

- 页面 SEO 内容区：差异化定位说明、使用教程、适用人群和常见问题（FAQ），新增 FAQPage 结构化数据。
- `og-image.png` 分享预览图与完整的 Open Graph / Twitter Card 大图元信息。
- IndexNow 密钥文件，用于必应等搜索引擎主动收录。
- 静态资源 Cache-Control：字体一年不可变缓存、图片等一天、HTML 短缓存并带 `s-maxage` 供 CDN 边缘缓存。

### Changed

- 站名与区块标题改为语义化 H1/H2 层级，补充面向长尾关键词的标题和描述。
- 志莽行书（Zhi Mang Xing，OFL）改为自托管子集字体（2.7KB），不再依赖 Google Fonts，改善国内加载；CSP 移除 `fonts.googleapis.com` / `fonts.gstatic.com`。

## [1.2.0] - 2026-07-29

### Added

- IndexedDB 本地自动保存与刷新恢复。
- `.atd.json` 项目文件无损导入导出。
- 三并发批量上传队列、进度展示和失败统计。
- 按文件名批量收录与重复字冲突保护。
- 请求体、上传文件、图片像素、字形总量、请求频率和 CPU 并发限制。
- 基础安全响应头、自动化测试和 push/PR CI。

### Changed

- 将图片处理方式改为面向素材场景的中文名称。
- CPU 密集型任务移入线程池，避免阻塞 FastAPI 事件循环。
- 精简桌面构建依赖与过时模块，统一发布包文件名。
- README 更新为当前无状态、本地优先架构。

### Fixed

- 强去噪流程未使用 closing 结果的问题。
- 图片裁剪遗漏最末行、最末列像素的问题。
- 预览字体 Object URL 未释放的问题。

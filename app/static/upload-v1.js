// Transport only. The server must see the original file, including its EXIF orientation.
const imageUpload = (() => {
    const KiB = 1024;
    let slowUntil = 0;

    function canStart(active, next, connection = navigator.connection) {
        if (!active.size) return true;
        if (active.size >= 2 || Date.now() < slowUntil || connection?.saveData ||
            ['slow-2g', '2g', '3g'].includes(connection?.effectiveType)) return false;
        // A proxy may still be forwarding the body after the browser reports 100%.
        for (const job of active) {
            if (job.phase === 'retry' || Math.max(job.file.size, next.file.size) >= 512 * KiB) {
                return false;
            }
        }
        return true;
    }

    async function pack(file) {
        if (file.size >= 64 * KiB && typeof CompressionStream === 'function') {
            try {
                const stream = file.stream().pipeThrough(new CompressionStream('gzip'));
                const blob = await new Response(stream).blob();
                if (blob.size <= file.size * 0.95) {
                    return { blob: blob.slice(0, blob.size, file.type), transport: 'gzip' };
                }
            } catch { /* Compression is optional, including on older mobile browsers. */ }
        }
        return { blob: file, transport: 'identity' };
    }

    function request(endpoint, form, update, attempt, transport, job) {
        return new Promise((resolve, reject) => {
            const xhr = new XMLHttpRequest();
            xhr.open('POST', endpoint);
            xhr.responseType = 'json';
            const started = performance.now();
            let uploaded;
            let watchdog;
            const watch = ms => {
                clearTimeout(watchdog);
                watchdog = setTimeout(() => xhr.abort(), ms);
            };
            xhr.upload.onprogress = event => {
                watch(60000);
                if (event.lengthComputable && event.total) {
                    update('upload', event.loaded / event.total);
                }
            };
            xhr.upload.onload = () => {
                uploaded = performance.now();
                if (uploaded - started > 8000) slowUntil = Date.now() + 60000;
                watch(120000);
                update('processing', 1);
            };
            xhr.onloadend = () => {
                clearTimeout(watchdog);
                const elapsed = Math.round(performance.now() - started);
                const timing = xhr.status ? xhr.getResponseHeader('Server-Timing') || '' : '';
                const metrics = { attempt, transport, status: xhr.status, elapsed };
                if (uploaded !== undefined) metrics.upload = Math.round(uploaded - started);
                for (const key of ['queue', 'process']) {
                    const entry = timing.split(',').map(s => s.trim()).find(s => s.startsWith(key + ';dur='));
                    if (entry) metrics[key] = Math.round(parseFloat(entry.split('=')[1]));
                }
                try { window.fontMonitoring?.uploadTiming?.(metrics); } catch { /* optional */ }
                if (xhr.status === 200) {
                    resolve(xhr.response);
                    return;
                }
                const temporary = [0, 408, 502, 504, 524].includes(xhr.status);
                const fallback = temporary ? '图片传输超时或网络中断' : '图片处理失败';
                const error = new Error(xhr.response?.detail || fallback);
                // Keep the receipt on the transient job, out of error reports.
                if (xhr.status === 400 && error.message === '未检测到有效墨迹') {
                    job.inkReceipt = xhr.getResponseHeader('X-Ink-Receipt');
                }
                error.status = xhr.status;
                error.retryable = temporary;
                reject(error);
            };
            update('upload', 0);
            watch(60000);
            try { xhr.send(form); } catch (error) {
                clearTimeout(watchdog);
                reject(error);
            }
        });
    }

    async function send(endpoint, job, update) {
        const { blob, transport } = await pack(job.file);
        const form = new FormData();
        form.append('file', blob, 'image');
        form.append('strategy', job.strategy);
        form.append('transport', transport);
        try {
            return await request(endpoint, form, update, 1, transport, job);
        } catch (error) {
            // This endpoint is stateless. Only retry a transient failure, never invalid artwork.
            if (!error.retryable) throw error;
            slowUntil = Date.now() + 60000;
            update('retry', 0);
            await new Promise(resolve => setTimeout(resolve, 1500));
            return request(endpoint, form, update, 2, transport, job);
        }
    }

    // Show only known messages. Keep file names out of the request and telemetry.
    function failureHelp(error, strategy) {
        if (error.message === '未检测到有效墨迹') {
            const gentle = ['strong', 'bgsub'].includes(strategy);
            return {
                reason: '未检测到有效墨迹',
                tip: gentle ? '去噪可能滤掉了细笔画，可改用扫描稿模式重试。也可以裁去大块留白后换图。'
                    : '请裁去多余留白、加深笔画后换图。也可以切换上方的处理模式再重试。',
                retry: true,
                strategy: gentle ? 'original' : undefined
            };
        }
        if (error.status === 413 || error.message?.includes('像素过大')) {
            return { reason: '图片过大', tip: '请裁剪到 2500 万像素以内，文件不超过 10 MB。', retry: false };
        }
        if (error.status === 415 || ['上传图片为空', '无法识别图片格式', '图片文件损坏或无法读取'].includes(error.message)) {
            return { reason: '图片无法读取', tip: '请检查图片是否完整，或另存为 PNG、JPG、WebP 或 BMP。', retry: false };
        }
        if (error.retryable) {
            return { reason: '网络中断或超时', tip: '请检查网络后重试。', retry: true };
        }
        if (error.status === 429) {
            return { reason: '请求过于频繁', tip: '请稍等一分钟再重试。', retry: true };
        }
        return { reason: '图片处理失败', tip: '请稍后重试，或换一张清晰的单字图片。', retry: true };
    }

    return { canStart, send, pack, failureHelp };
})();

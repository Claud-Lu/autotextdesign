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

    function request(endpoint, form, update, attempt, transport) {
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
            return await request(endpoint, form, update, 1, transport);
        } catch (error) {
            // This endpoint is stateless. Only retry a transient failure, never invalid artwork.
            if (!error.retryable) throw error;
            slowUntil = Date.now() + 60000;
            update('retry', 0);
            await new Promise(resolve => setTimeout(resolve, 1500));
            return request(endpoint, form, update, 2, transport);
        }
    }

    return { canStart, send, pack };
})();

(() => {
    const config = window.fontMonitoringConfig;
    if (!config?.enabled || !window.HealthGuardSDK) return;
    try {
        const client = window.HealthGuardSDK.createHealthGuardClient({
            // The SDK uses a local label. The server assigns the real project.
            appKey: 'local',
            async transport(batch, endpoint) {
                const events = batch.events.map(({ appKey, ...event }) => event);
                const body = JSON.stringify({ events });
                const response = await fetch(endpoint, {
                    method: 'POST', credentials: 'omit', mode: 'same-origin', redirect: 'error',
                    headers: { 'Content-Type': 'application/json' }, body,
                    keepalive: new TextEncoder().encode(body).byteLength <= 60000,
                });
                if (!response.ok || (await response.json()).accepted !== events.length) {
                    throw new Error('Monitoring delivery failed');
                }
            },
            endpoint: new URL(config.endpoint, location.origin).href,
            release: config.release,
            buildRelease: config.buildRelease || undefined,
            environment: 'production',
            autoCapture: true,
            webDiagnostics: true,
        });
        // Report handled business failures too. Do not include files, glyphs or project contents.
        window.fontMonitoring = {
            capture(error, phase) {
                try { client.captureException(error, { component: 'font-maker', phase }); }
                catch { /* Monitoring must never interrupt editing or saving. */ }
            },
            uploadTiming(metrics) {
                try {
                    client.addBreadcrumb({ type: 'manual', message: 'image.transfer', data: metrics });
                    for (const key of ['upload', 'queue', 'process']) {
                        if (Number.isFinite(metrics[key])) {
                            client.capturePerformance({ name: 'image.' + key + '.ms', value: metrics[key] });
                        }
                    }
                } catch { /* Timing is optional. */ }
            },
            flush() { return client.flush(); },
        };
        window.addEventListener('pagehide', () => { void client.flush(); });
    } catch {
        // The editor remains usable when monitoring cannot initialize.
    }
})();

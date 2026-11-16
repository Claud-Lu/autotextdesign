(() => {
    const config = window.fontMonitoringConfig;
    if (!config?.enabled || !config.appKey || !window.HealthGuardSDK) return;
    try {
        const client = window.HealthGuardSDK.createHealthGuardClient({
            appKey: config.appKey,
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
            flush() { return client.flush(); },
        };
        window.addEventListener('pagehide', () => { void client.flush(); });
    } catch {
        // The editor remains usable when monitoring cannot initialize.
    }
})();

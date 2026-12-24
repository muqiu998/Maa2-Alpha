/**
 * Host half of the Arknights progress panel.
 *
 * Exposes the read-only progress JSON route used by the Web client, the
 * browser-guarded desktop launch route, and the localhost-only chat bridge
 * used by the standalone Frostline game-control page.
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { attachFrostlineChat } from './chat.js';
import { ProgressStore } from './progress.js';

export const name = 'arknights-progress';

const PLUGIN_DIR = path.dirname(fileURLToPath(import.meta.url));
const DESKTOP_ROUTE = '/api/arknights-progress/desktop';

function sendJson(response, status, value, method) {
  const body = JSON.stringify(value);
  response.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
    'content-length': Buffer.byteLength(body),
  });
  response.end(method === 'HEAD' ? undefined : body);
}

function desktopLauncherPath(config) {
  const configured =
    config && typeof config.desktopLauncherPath === 'string' ? config.desktopLauncherPath.trim() : '';
  if (configured) return path.resolve(PLUGIN_DIR, configured);
  // The desktop board is a sibling project in this workspace. A deployment
  // can point desktopLauncherPath at a different Frostline.vbs.
  return path.resolve(PLUGIN_DIR, '..', 'frostline', 'Frostline.vbs');
}

function isFile(filePath) {
  try {
    return fs.statSync(filePath).isFile();
  } catch {
    return false;
  }
}

function desktopPrerequisites(launcher) {
  const appDir = path.dirname(launcher);
  return [
    path.join(appDir, 'FrostlineHidden.cmd'),
    path.join(appDir, 'main.py'),
    path.join(appDir, '.venv', 'Scripts', 'pythonw.exe'),
  ];
}

function launchDesktop(launcher) {
  return new Promise((resolve) => {
    let child;
    try {
      child = spawn('wscript.exe', [launcher], {
        detached: true,
        stdio: 'ignore',
        windowsHide: true,
      });
    } catch (error) {
      resolve({ ok: false, error: error && error.message ? error.message : String(error) });
      return;
    }

    let settled = false;
    let timer;
    const finish = (result) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (result.ok && child) child.unref();
      resolve(result);
    };

    // wscript normally returns as soon as the hidden cmd/pythonw launcher has
    // been started. A stuck launcher (for example a missing-runtime message
    // box) must be reported as a failure instead of a silent success.
    timer = setTimeout(
      () => finish({ ok: false, error: '启动器没有在限定时间内返回' }),
      3000
    );
    child.once('error', (error) => {
      finish({ ok: false, error: error && error.message ? error.message : String(error) });
    });
    child.once('exit', (code, signal) => {
      if (code === 0) finish({ ok: true });
      else finish({ ok: false, error: `wscript exited with code ${String(code)}, signal ${String(signal)}` });
    });
  });
}

export function apply(ctx, config) {
  const store = new ProgressStore(config || {});

  ctx.inject(['webServer'], (scoped) => {
    scoped.effect(
      () =>
        scoped.webServer.register({
          kind: 'exact',
          path: '/api/arknights-progress',
          handler(request, response) {
            const method = request.method || 'GET';
            if (method !== 'GET' && method !== 'HEAD') {
              response.writeHead(405, { allow: 'GET, HEAD' });
              response.end();
              return;
            }
            try {
              const url = new URL(request.url || '/', 'http://dsh.local');
              const chapter = url.searchParams.get('chapter') || undefined;
              sendJson(response, 200, store.getState(chapter), method);
            } catch (error) {
              sendJson(
                response,
                500,
                { error: error && error.message ? error.message : String(error) },
                method
              );
            }
          },
        }),
      'arknights-progress: HTTP route'
    );
  });

  // The standalone Frostline window talks to a dedicated DSH game-control
  // Session through a localhost-only, token-protected bridge.
  ctx.inject(
    ['webServer', 'sessionController', 'sessions', 'permissionPresets'],
    (scoped) => {
      try {
        attachFrostlineChat(scoped, config || {}, path.dirname(desktopLauncherPath(config)));
      } catch (error) {
        scoped.logger?.warn?.(
          'arknights-progress: could not attach the Frostline chat bridge: %s',
          error && error.message ? error.message : String(error)
        );
      }
    }
  );

  // The desktop launch is a POST guarded by DSH's connection fence: it checks
  // the browser's login and Host/Origin before any local process is started.
  ctx.inject(['webServer', 'connection'], (scoped) => {
    scoped.effect(
      () =>
        scoped.webServer.register({
          kind: 'exact',
          path: DESKTOP_ROUTE,
          handler: async (request, response) => {
            const rejection = scoped.connection.requestRejection(request);
            if (rejection !== undefined) {
              response.writeHead(rejection);
              response.end();
              return;
            }
            if ((request.method || 'GET') !== 'POST') {
              response.writeHead(405, { allow: 'POST' });
              response.end();
              return;
            }
            if (process.platform !== 'win32') {
              sendJson(response, 400, { error: '桌面版目前仅支持 Windows' }, 'POST');
              return;
            }

            const launcher = desktopLauncherPath(config);
            if (!isFile(launcher)) {
              sendJson(response, 404, { error: `找不到桌面版启动器：${launcher}` }, 'POST');
              return;
            }
            const missing = desktopPrerequisites(launcher).filter((file) => !isFile(file));
            if (missing.length > 0) {
              sendJson(
                response,
                503,
                { code: 'desktop-incomplete', error: `桌面版文件不完整，缺少：${missing.join('、')}` },
                'POST'
              );
              return;
            }

            const result = await launchDesktop(launcher);
            if (!result.ok) {
              sendJson(response, 502, { error: result.error || '无法启动桌面版' }, 'POST');
              return;
            }
            sendJson(response, 200, { ok: true }, 'POST');
          },
        }),
      'arknights-progress: desktop launch route'
    );
  });
}

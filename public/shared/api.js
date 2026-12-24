let csrf = '';
let gettingStatus;

async function requestJSON(path, options) {
  let response;
  try {
    response = await fetch(path, {credentials:'same-origin', cache:'no-store', ...options});
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw Object.assign(new Error('Offline'), {code:'offline'});
  }
  if (!response.headers?.get('Content-Type')?.includes('application/json')) {
    throw Object.assign(new Error('Static preview'), {code:'offline', status:response.status});
  }
  const result = await response.json();
  if (!response.ok) {
    throw Object.assign(new Error(result.error), {code:result.error, status:response.status});
  }
  if (path === '/api/status') csrf = result.csrf;
  return result;
}

export async function api(path, {method='GET', body, signal} = {}) {
  if (!path.startsWith('/api/')) throw new Error('Invalid API path');
  const timeout = signal ?? AbortSignal.timeout(12000);
  if (path === '/api/status') {
    gettingStatus ??= requestJSON(path, {signal:timeout}).finally(() => { gettingStatus = null; });
    return gettingStatus;
  }
  if (method === 'GET') return requestJSON(path, {signal:timeout});
  if (!csrf) await api('/api/status');
  const send = () => requestJSON(path, {
    method, signal:timeout, body:JSON.stringify(body ?? {}),
    headers:{'Content-Type':'application/json', 'X-CSRF-Token':csrf}
  });
  try {
    return await send();
  } catch (error) {
    // A second tab may have initialized the cookie concurrently. Retry only
    // when the server rejected the request before running the handler.
    if (error.code !== 'csrf_required') throw error;
    await api('/api/status');
    return send();
  }
}

export async function session() {
  try { return (await api('/api/status')).user; }
  catch { return null; }
}

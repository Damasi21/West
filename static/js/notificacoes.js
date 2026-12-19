(() => {
    const root = document.querySelector('[data-system-notifications]');
    if (!root) return;
    const toggle = root.querySelector('#navbar-notifications-toggle');
    const badge = root.querySelector('[data-notification-badge]');
    const list = root.querySelector('[data-notification-list]');
    const empty = root.querySelector('[data-notification-empty]');
    const form = root.querySelector('[data-notifications-read-form]');
    const readAll = root.querySelector('[data-notifications-read-all]');
    const status = root.querySelector('[data-notification-status]');
    const label = root.dataset.companyName ? `Notificações de ${root.dataset.companyName}` : 'Notificações';
    let busy = false, paused = false;
    async function markRead(id) {
        const data = new FormData(form); if (id) data.set('id', String(id));
        const response = await fetch(root.dataset.readUrl, {method: 'POST', credentials: 'same-origin', body: data, headers: {'Accept': 'application/json'}});
        if (!response.ok || response.redirected) throw new Error('Não foi possível marcar o aviso como lido.');
    }
    async function refresh() {
        if (busy || paused || document.visibilityState === 'hidden') return;
        busy = true;
        try {
            const response = await fetch(root.dataset.listUrl, {credentials: 'same-origin', headers: {'Accept': 'application/json'}});
            if (response.redirected || response.status === 401 || response.status === 403) {paused = true; return;}
            if (!response.ok) throw new Error('Não foi possível atualizar as notificações.');
            const data = await response.json();
            badge.hidden = !data.nao_lidas; badge.textContent = data.nao_lidas > 99 ? '99+' : String(data.nao_lidas);
            toggle.setAttribute('aria-label', data.nao_lidas ? `${label}: ${data.nao_lidas} não lidas` : label);
            readAll.hidden = !data.nao_lidas;
            list.replaceChildren(); empty.hidden = data.itens.length > 0; status.textContent = '';
            data.itens.forEach(item => {
                const url = new URL(item.url, location.origin);
                if (url.origin !== location.origin || !['http:', 'https:'].includes(url.protocol)) return;
                const li = document.createElement('li');
                const link = document.createElement('a'); link.href = url.href;
                link.className = `notification-entry${item.lida ? '' : ' is-unread'}`;
                const title = document.createElement('strong'); title.textContent = item.titulo;
                const icon = document.createElement('i'); icon.className = `bi ${item.tom === 'danger' ? 'bi-exclamation-octagon text-danger' : 'bi-exclamation-triangle text-warning'}`; icon.setAttribute('aria-hidden', 'true');
                const message = document.createElement('span'); message.textContent = item.mensagem;
                const time = document.createElement('small'); time.textContent = new Date(item.data).toLocaleString('pt-BR');
                link.append(icon, title, message, time); li.append(link); list.append(li);
                link.addEventListener('click', async event => {
                    event.preventDefault();
                    try {if (!item.lida) await markRead(item.id);} catch (_) { /* Reading remains retryable after navigation. */ }
                    location.assign(url.href);
                });
            });
        } catch (error) {status.textContent = error.message;}
        finally {busy = false;}
    }
    form.addEventListener('submit', async event => {
        event.preventDefault(); event.stopPropagation(); readAll.disabled = true;
        try {await markRead(); await refresh();} catch (error) {status.textContent = error.message;}
        finally {readAll.disabled = false;}
    });
    root.addEventListener('show.bs.dropdown', refresh);
    document.addEventListener('visibilitychange', () => {if (document.visibilityState === 'visible') refresh();});
    window.addEventListener('focus', refresh);
    setInterval(refresh, 60000); refresh();
})();

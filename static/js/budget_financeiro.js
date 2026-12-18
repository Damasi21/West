(() => {
    const root = document.querySelector('[data-budget-financeiro]');
    if (!root) return;
    const search = root.querySelector('[data-budget-search]');
    const rows = [...root.querySelectorAll('[data-budget-row]')];
    const normalize = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase().trim();
    search?.addEventListener('input', () => {
        const query = normalize(search.value);
        let visible = 0;
        rows.forEach((row, index) => {
            row.hidden = query ? !normalize(row.dataset.search).includes(query) : index >= 6;
            if (!row.hidden) visible++;
        });
        root.querySelector('[data-budget-search-status]').textContent = query
            ? (visible ? `${visible} item(ns) encontrado(s).` : 'Nenhum item encontrado.')
            : `${visible} de ${rows.length} itens. Busque para encontrar os demais.`;
    });
    const modal = document.getElementById('budget-details-modal');
    if (!modal || !window.bootstrap) return;
    const dialog = bootstrap.Modal.getOrCreateInstance(modal);
    const table = modal.querySelector('[data-budget-detail-rows]');
    const status = modal.querySelector('[data-budget-detail-status]');
    const more = modal.querySelector('[data-budget-load-more]');
    let selected = null, page = 0, controller = null, version = 0, loading = false;
    async function load(nextPage, requestVersion) {
        const restoreFocus = document.activeElement === more;
        loading = true; more.disabled = true;
        status.className = 'small text-secondary mb-3'; status.textContent = 'Carregando contas...';
        controller?.abort(); controller = new AbortController();
        const url = new URL(root.dataset.detailsUrl, location.origin);
        url.search = new URLSearchParams({token: root.dataset.detailsToken, empresa: selected.company,
            codigo: selected.code, pagina: String(nextPage)});
        try {
            const response = await fetch(url, {signal: controller.signal, credentials: 'same-origin', headers: {'Accept': 'application/json'}});
            if (!response.ok || !response.headers.get('content-type')?.includes('application/json'))
                throw new Error('Não foi possível consultar as contas. Atualize a tela e tente novamente.');
            const data = await response.json();
            if (requestVersion !== version) return;
            data.linhas.forEach(item => {
                const tr = document.createElement('tr');
                [item.fornecedor, item.nf, item.data, item.data_pagamento, item.valor_fmt].forEach((value, index) => {
                    const td = document.createElement('td'); td.textContent = value;
                    if (index === 4) td.className = 'text-end text-nowrap';
                    tr.append(td);
                });
                table.append(tr);
            });
            modal.querySelector('[data-budget-period]').textContent = data.periodo;
            modal.querySelector('[data-budget-detail-count]').textContent = `${data.quantidade} conta(s)`;
            modal.querySelector('[data-budget-detail-total]').textContent = `Total do gasto: ${data.total_fmt}`;
            status.textContent = data.quantidade ? '' : 'Não há pagamentos efetivos para este item no período selecionado.';
            more.hidden = !data.tem_proxima; page = nextPage;
        } catch (error) {
            if (error.name !== 'AbortError' && requestVersion === version) {
                status.className = 'alert alert-warning'; status.textContent = error.message;
            }
        } finally {
            if (requestVersion === version) {
                loading = false; more.disabled = false;
                if (restoreFocus && modal.classList.contains('show'))
                    (more.hidden ? modal.querySelector('.btn-close') : more).focus();
            }
        }
    }
    root.addEventListener('click', event => {
        const button = event.target.closest('[data-budget-item]');
        if (!button) return;
        selected = {company: button.dataset.company, code: button.dataset.code};
        version++; page = 0; table.replaceChildren(); more.hidden = true;
        modal.querySelector('#budget-details-title').textContent = button.dataset.name;
        ['[data-budget-period]', '[data-budget-detail-count]', '[data-budget-detail-total]'].forEach(s => modal.querySelector(s).textContent = '');
        dialog.show(); load(1, version);
    });
    more.addEventListener('click', () => {if (!loading) load(page + 1, version);});
    modal.addEventListener('hidden.bs.modal', () => {version++; controller?.abort(); loading = false;});
})();

"""Consumo financeiro do Budget a partir dos títulos locais de contas a pagar."""
from collections import defaultdict
from decimal import Decimal
from django.db.models import F, Sum, Subquery, Max
from django.db.models.functions import Trim, Upper
from apps.empresas.models import ContaPagarOmie, MovimentoFinanceiroOmie, CategoriaOmie, DepartamentoOmie, ProjetoOmie
from .finance_filters import registros_com_conta_visivel_financeiro
from .titulos_financeiros_services import _decimal, _filtrar_codigos, _selecionado


# Keep the reference date explicit; shared by dashboard and previous-year cards.
DATA_REFERENCIA = "data_previsao"


def _rateio(itens, codigo_chave, percentual_chave, valor_chave, total):
    parcelas = defaultdict(Decimal)
    for item in itens if isinstance(itens, list) else []:
        if not isinstance(item, dict):
            continue
        codigo = str(item.get(codigo_chave) or "").strip()
        if not codigo:
            continue
        if item.get(percentual_chave) not in (None, ""):
            fracao = max(Decimal("0"), _decimal(item[percentual_chave])) / 100
        elif total > 0 and item.get(valor_chave) not in (None, ""):
            fracao = max(Decimal("0"), _decimal(item[valor_chave])) / total
        else:
            continue
        parcelas[codigo] += fracao
    soma = sum(parcelas.values(), Decimal("0"))
    if soma > 1:
        parcelas = {c: f / soma for c, f in parcelas.items()}
    return parcelas


def _lancamentos_financeiros(inicio, fim, empresas_ids, dimensao, projetos=None, departamentos=None, categorias=None, referencia=None):
    queryset = ContaPagarOmie.objects.filter(empresa_id__in=empresas_ids, empresa__ativa=True, ativo_omie=True)
    queryset = queryset.annotate(data_budget=F(DATA_REFERENCIA), status_budget=Upper(Trim("status_titulo"))).filter(
        data_budget__range=(inicio, fim), valor_documento__gt=0,
    ).exclude(status_budget__in=["CANCELADO", "EXCLUIDO", "ESTORNADO"])
    queryset = registros_com_conta_visivel_financeiro(queryset, "id_conta_corrente")
    queryset = _filtrar_codigos(queryset, "codigo_projeto", projetos)
    if dimensao == "projeto" and referencia is not None:
        try:
            codigo_projeto = int(referencia)
        except (ValueError, TypeError):
            return
        if not -9223372036854775808 <= codigo_projeto <= 9223372036854775807:
            return
        queryset = queryset.filter(codigo_projeto=codigo_projeto)
    departamentos, categorias = set(departamentos or []), set(categorias or [])
    pagamentos = MovimentoFinanceiroOmie.objects.filter(
        empresa_id__in=empresas_ids, codigo_titulo__in=Subquery(queryset.values("codigo_lancamento_omie")),
        ativo_omie=True, natureza="P", valor_pago__gt=0, data_pagamento__isnull=False,
    ).annotate(status_budget=Upper(Trim("status"))).exclude(status_budget__in=["CANCELADO", "EXCLUIDO", "ESTORNADO"])
    pagamentos = registros_com_conta_visivel_financeiro(pagamentos, "codigo_conta_corrente")
    pagos = {(p["empresa_id"],p["codigo_titulo"]): p for p in pagamentos.values("empresa_id","codigo_titulo").annotate(total=Sum("valor_pago"), ultima_data=Max("data_pagamento"))}
    for conta in queryset.select_related("fornecedor", "empresa").order_by("data_previsao", "codigo_lancamento_omie", "pk").iterator(chunk_size=1000):
        pagamento = pagos.get((conta.empresa_id,conta.codigo_lancamento_omie), {})
        pago = _decimal(pagamento.get("total"))
        if pago <= 0:
            continue
        total = _decimal(conta.valor_documento)
        cats = _rateio(conta.categorias, "codigo_categoria", "percentual", "valor", total)
        if not cats and conta.codigo_categoria:
            cats = {str(conta.codigo_categoria): Decimal("1")}
        deps = _rateio(conta.distribuicao, "cCodDep", "nPerDep", "nValDep", total)
        cats = {c:f for c,f in cats.items() if not categorias or _selecionado(conta.empresa_id,c,categorias)}
        deps = {c:f for c,f in deps.items() if not departamentos or _selecionado(conta.empresa_id,c,departamentos)}
        fracao_cat = sum(cats.values(), Decimal("0")) if categorias else Decimal("1")
        fracao_dep = sum(deps.values(), Decimal("0")) if departamentos else Decimal("1")
        parcelas = defaultdict(Decimal)
        if dimensao == "projeto":
            if conta.codigo_projeto is not None:
                parcelas[str(conta.codigo_projeto)] += pago * fracao_cat * fracao_dep
        elif dimensao == "categoria":
            for c,f in cats.items():
                parcelas[c] += pago * f * fracao_dep
        else:
            for c,f in deps.items():
                parcelas[c] += pago * f * fracao_cat
        yield conta, parcelas, pagamento.get("ultima_data")


def gastos_financeiros(inicio, fim, empresas_ids, dimensao, projetos=None, departamentos=None, categorias=None):
    gastos = defaultdict(Decimal)
    modelo, codigo, descricao = {
        "projeto": (ProjetoOmie, "codigo", "nome"),
        "departamento": (DepartamentoOmie, "codigo", "descricao"),
        "categoria": (CategoriaOmie, "codigo", "descricao"),
    }[dimensao]
    nomes = {(r["empresa_id"], str(r[codigo])): r[descricao]
             for r in modelo.objects.filter(empresa_id__in=empresas_ids).values("empresa_id", codigo, descricao)}
    for conta, parcelas, _ in _lancamentos_financeiros(inicio, fim, empresas_ids, dimensao, projetos, departamentos, categorias):
        for referencia, valor in parcelas.items():
            gastos[(conta.empresa_id, referencia)] += valor
    return gastos, nomes


def detalhes_gastos_financeiros(inicio, fim, empresa_id, dimensao, referencia, projetos=None,
                               departamentos=None, categorias=None, pagina=1, tamanho=50):
    from .dre_services import _formatar_moeda
    linhas, total, quantidade = [], Decimal("0"), 0
    # The very same iterator and rateios feed both the ranking and this modal.
    for conta, parcelas, data_pagamento in _lancamentos_financeiros(
        inicio, fim, [empresa_id], dimensao, projetos, departamentos, categorias, referencia=referencia,
    ):
        valor = parcelas.get(referencia, Decimal("0"))
        if valor <= 0:
            continue
        total += valor
        quantidade += 1
        if (pagina - 1) * tamanho < quantidade <= pagina * tamanho:
            fornecedor = conta.fornecedor
            linhas.append({
                "codigo": conta.codigo_lancamento_omie,
                "fornecedor": (fornecedor.razao_social or fornecedor.nome_fantasia or "Fornecedor não identificado") if fornecedor else "Fornecedor não identificado",
                "nf": conta.numero_documento_fiscal or "—",
                "documento": conta.numero_documento or "—",
                "data": conta.data_previsao.strftime("%d/%m/%Y"),
                "data_pagamento": data_pagamento.strftime("%d/%m/%Y") if data_pagamento else "—",
                "valor": str(valor), "valor_fmt": _formatar_moeda(valor),
            })
    return {"linhas": linhas, "total": str(total), "total_fmt": _formatar_moeda(total),
            "quantidade": quantidade, "pagina": pagina, "tem_proxima": quantidade > pagina * tamanho}

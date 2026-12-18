import json
from io import BytesIO
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from apps.dashboards.analise_clientes_services import analise_clientes_comercial
from apps.dashboards.analise_preco_saving_services import (
    analise_preco_saving_compras,
)
from apps.dashboards.aprovacao_pagamentos_services import (
    painel_aprovacao_pagamentos,
    salvar_aprovacoes_pagamentos,
)
from apps.dashboards.budget_services import budget_compras
from apps.dashboards.curva_abc_fornecedores_services import (
    curva_abc_fornecedores_compras,
)
from apps.dashboards.curva_abc_produtos_services import (
    TIPO_CURVA_ESTOQUE,
    curva_abc_produtos_estoque,
    limites_curva_abc_validos,
    tipo_curva_abc_valido,
)
from apps.dashboards.desempenho_vendedores_services import desempenho_vendedores
from apps.dashboards.dre_services import dre_gerencial
from apps.dashboards.faturamento_services import (
    TIPOS_FATURAMENTO,
    TIPOS_FATURAMENTO_PADRAO,
    _formatar_moeda,
    faturamento_comercial,
    linhas_excel_faturamento_produtos,
    linhas_excel_faturamento_servicos,
)
from apps.dashboards.fluxo_caixa_services import (
    fluxo_de_caixa,
    fluxo_de_caixa_horizontal,
)
from apps.dashboards.inadimplencia_services import inadimplencia
from apps.dashboards.kardex_services import kardex_estoque
from apps.dashboards.margem_rentabilidade_services import (
    margem_rentabilidade_comercial,
)
from apps.dashboards.ruptura_estoque_services import ruptura_estoque
from apps.dashboards.score_fornecedores_services import score_fornecedores_compras
from apps.dashboards.visao_geral_services import visao_geral_financeira
from apps.dashboards.titulos_financeiros_services import carteira_financeira
from apps.dashboards.filtros_modulo import campos_compartilhados, compartilhamento_ativo, herdar_filtros
from apps.dashboards.contas_pagar_local_views import pode_cadastrar_conta_local
from apps.dashboards.contas_pagar_permissions import contas_locais_visiveis
from apps.empresas.models import IntegracaoOmie, SincronizacaoOmie
from apps.empresas.omie import OmieAPIError, incluir_pedido_compra_ruptura
from apps.empresas.services import (
    areas_permitidas_usuario,
    dashboards_permitidos_usuario,
    empresas_permitidas_no_grupo,
    obter_empresa_permitida,
    usuario_admin_empresa,
    usuario_gestor_empresa,
    usuario_pode_acessar_area,
    usuario_pode_acessar_dashboard,
)


AREAS = {
    "comercial": {
        "titulo": "Comercial",
        "subtitulo": "Vendas, faturamento, clientes e desempenho comercial.",
        "icone": "bi-graph-up-arrow",
        "imagem": "vendas.png",
        "cor": "primary",
        "dashboards": [
            {
                "slug": "faturamento",
                "titulo": "Faturamento",
                "descricao": "Acompanhe faturamento, pedidos emitidos e top itens.",
                "icone": "bi-bar-chart-line",
            },
            {
                "slug": "desempenho-de-vendedores",
                "titulo": "Desempenho de vendedores",
                "descricao": "Compare metas, resultados e produtividade da equipe.",
                "icone": "bi-person-workspace",
            },
            {
                "slug": "analise-de-clientes",
                "titulo": "Análise de clientes",
                "descricao": "Entenda a carteira, recorrência e concentração das vendas.",
                "icone": "bi-people",
            },
            {
                "slug": "margem-e-rentabilidade",
                "titulo": "Margem e Rentabilidade",
                "descricao": "Veja os produtos e categorias com maior participação.",
                "icone": "bi-bullseye",
            },
        ],
    },
    "financeiro": {
        "titulo": "Financeiro",
        "subtitulo": "Receitas, despesas, fluxo de caixa e resultados.",
        "icone": "bi-cash-coin",
        "imagem": "financeiro.png",
        "cor": "success",
        "dashboards": [
            {"slug": "budget", "titulo": "Budget", "descricao": "Acompanhe orçamentos por projeto, departamento e categoria.", "icone": "bi-wallet2"},
            {
                "slug": "fluxo-de-caixa",
                "titulo": "Fluxo de caixa",
                "descricao": "Acompanhe entradas, saídas e saldo ao longo do período.",
                "icone": "bi-arrow-left-right",
            },
            {
                "slug": "dre-gerencial",
                "titulo": "DRE gerencial",
                "descricao": "Visualize receitas, custos, despesas e resultado.",
                "icone": "bi-file-earmark-spreadsheet",
            },
            {
                "slug": "visao-geral",
                "titulo": "Visao Geral",
                "descricao": "Acompanhe recebimentos, pagamentos, resultado e margem.",
                "icone": "bi-columns-gap",
            },
            {
                "slug": "inadimplencia",
                "titulo": "Inadimplencia",
                "descricao": "Monitore exposicao, aging, recuperacao e top devedores.",
                "icone": "bi-exclamation-octagon",
            },
            {
                "slug": "aprovacao-de-pagamentos",
                "titulo": "Aprovacao de pagamentos",
                "descricao": "Aprove, reagende e acompanhe os pagamentos do dia.",
                "icone": "bi-check2-square",
            },
            {
                "slug": "contas-a-pagar",
                "titulo": "Contas a pagar",
                "descricao": "Saldos em aberto, vencimentos, fornecedores e categorias.",
                "icone": "bi-wallet2",
            },
            {
                "slug": "contas-a-receber",
                "titulo": "Contas a receber",
                "descricao": "Saldos em aberto, vencimentos, clientes e categorias.",
                "icone": "bi-cash-stack",
            },
        ],
    },
    "compras": {
        "titulo": "Compras",
        "subtitulo": "Pedidos, fornecedores, prazos e evolução das compras.",
        "icone": "bi-cart-check",
        "imagem": "compras.png",
        "cor": "warning",
        "dashboards": [
            {
                "slug": "budget",
                "titulo": "Budget",
                "descricao": "Compare budget, compras realizadas e itens estourados.",
                "icone": "bi-wallet2",
            },
            {
                "slug": "score-de-fornecedor",
                "titulo": "Score de fornecedor",
                "descricao": "Avalie fornecedores por prazo, NF, preco e lead time.",
                "icone": "bi-award",
            },
            {
                "slug": "curva-abc",
                "titulo": "Curva ABC",
                "descricao": "Classifique itens por relevancia de valor e consumo.",
                "icone": "bi-sort-down-alt",
            },
            {
                "slug": "analise-preco-saving",
                "titulo": "Análise de Preço & Saving",
                "descricao": "Compare variações de preço, economias e perdas por categoria.",
                "icone": "bi-graph-down-arrow",
            },
        ],
    },
    "estoque": {
        "titulo": "Estoque",
        "subtitulo": "Posição, giro, cobertura e movimentação dos produtos.",
        "icone": "bi-box-seam",
        "imagem": "estoque.png",
        "cor": "info",
        "dashboards": [
            {
                "slug": "kardex",
                "titulo": "Kardex",
                "descricao": "Acompanhe saldos, valor, cobertura e ultimas movimentacoes por produto.",
                "icone": "bi-clipboard-data",
            },
            {
                "slug": "curva-abc",
                "titulo": "Curva ABC",
                "descricao": "Classifique produtos por participacao no valor em estoque.",
                "icone": "bi-sort-down-alt",
            },
            {
                "slug": "ruptura-de-estoque",
                "titulo": "Ruptura de Estoque",
                "descricao": "Antecipe faltas, cobertura critica e reposicoes sugeridas.",
                "icone": "bi-exclamation-triangle",
            },
        ],
    },
    "auditor": {
        "titulo": "Auditor",
        "subtitulo": "Auditoria, conferencias, logs e acompanhamento operacional.",
        "icone": "bi-shield-check",
        "imagem": "auditor.png",
        "cor": "danger",
        "dashboards": [
            {"slug": "visao-geral", "titulo": "Visao geral", "icone": "bi-shield-check", "descricao": "Execucoes, cobertura e acompanhamento."},
            {"slug": "alertas", "titulo": "Central de alertas", "icone": "bi-exclamation-triangle", "descricao": "Casos, evidencias e tratamento."},
            {"slug": "regras", "titulo": "Regras e politicas", "icone": "bi-sliders", "descricao": "Criterios e parametros da empresa."},
        ],
    },
}


def _ruptura_pedidos_key(empresa):
    return f"ruptura_pedidos:{empresa.pk}"


def _ruptura_pedidos_estado(request, empresa):
    return request.session.get(_ruptura_pedidos_key(empresa), {})


def _decimal_payload(valor):
    texto = str(valor or "0").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return Decimal(texto)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _json_body(request):
    try:
        return json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return None


def _dashboard_habilitado(area_slug, dashboard_slug):
    if area_slug == "financeiro" and dashboard_slug == "aprovacao-de-pagamentos":
        return settings.ENABLE_PAYMENT_APPROVAL_DASHBOARD
    return True


def areas_habilitadas():
    areas = {}
    for area_slug, area in AREAS.items():
        dashboards = [
            dashboard
            for dashboard in area["dashboards"]
            if _dashboard_habilitado(area_slug, dashboard["slug"])
        ]
        areas[area_slug] = {**area, "dashboards": dashboards}
    return areas

MESES = (
    (1, "Janeiro"),
    (2, "Fevereiro"),
    (3, "Março"),
    (4, "Abril"),
    (5, "Maio"),
    (6, "Junho"),
    (7, "Julho"),
    (8, "Agosto"),
    (9, "Setembro"),
    (10, "Outubro"),
    (11, "Novembro"),
    (12, "Dezembro"),
)

REGIMES_FINANCEIROS = {
    "caixa": "Caixa",
    "competencia": "Competencia",
}


def _periodos_disponiveis(periodo_selecionado):
    periodos = []
    for ano in range(date.today().year, date.today().year - 6, -1):
        trimestres = []
        for trimestre in range(1, 5):
            meses = []
            primeiro_mes = (trimestre - 1) * 3 + 1
            for numero, nome in MESES[primeiro_mes - 1 : primeiro_mes + 2]:
                valor = f"mes-{ano}-{numero:02d}"
                meses.append(
                    {
                        "nome": nome,
                        "valor": valor,
                        "selecionado": valor == periodo_selecionado,
                    }
                )
            valor_trimestre = f"tri-{ano}-{trimestre}"
            trimestres.append(
                {
                    "numero": trimestre,
                    "valor": valor_trimestre,
                    "selecionado": valor_trimestre == periodo_selecionado,
                    "aberto": valor_trimestre == periodo_selecionado
                    or any(mes["selecionado"] for mes in meses),
                    "meses": meses,
                }
            )
        valor_ano = f"ano-{ano}"
        periodos.append(
            {
                "ano": ano,
                "valor": valor_ano,
                "selecionado": valor_ano == periodo_selecionado,
                "aberto": valor_ano == periodo_selecionado
                or any(
                    trimestre["selecionado"] or trimestre["aberto"]
                    for trimestre in trimestres
                ),
                "trimestres": trimestres,
            }
        )
    return periodos


def _valor_periodo_valido(valor):
    if valor == "personalizado":
        return valor
    valores = {
        periodo["valor"]
        for periodo in _periodos_disponiveis("")
    }
    for periodo in _periodos_disponiveis(""):
        for trimestre in periodo["trimestres"]:
            valores.add(trimestre["valor"])
            valores.update(mes["valor"] for mes in trimestre["meses"])
    return valor if valor in valores else f"ano-{date.today().year}"


def _datas_periodo_especifico(valor, data_inicio, data_fim):
    if valor != "personalizado":
        return "", ""
    inicio = parse_date(data_inicio or "")
    fim = parse_date(data_fim or "")
    if not inicio or not fim or inicio > fim:
        return "", ""
    return inicio.isoformat(), fim.isoformat()


def _rotulo_periodo(valor, data_inicio="", data_fim=""):
    if valor == "personalizado":
        inicio = parse_date(data_inicio)
        fim = parse_date(data_fim)
        if inicio and fim:
            return f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}"
        return "Período específico"
    partes = valor.split("-")
    if partes[0] == "ano":
        return partes[1]
    if partes[0] == "tri":
        return f"{partes[1]} · {partes[2]}º trimestre"
    numero_mes = int(partes[2])
    return f"{MESES[numero_mes - 1][1]} de {partes[1]}"


def _valores_validos(selecionados, permitidos):
    permitidos = set(permitidos)
    return [valor for valor in selecionados if valor in permitidos]


def _valores_para_consulta(selecionados, opcoes):
    todos = [item["valor"] for item in opcoes]
    if not selecionados or set(selecionados) == set(todos):
        return []
    return selecionados


def _codigos_filtro_composto(selecionados):
    codigos = []
    for valor in selecionados:
        partes = str(valor).split(":", 1)
        codigos.append(partes[1] if len(partes) == 2 else str(valor))
    return codigos


def _categorias_em_arvore(categorias):
    pais = []
    filhos_por_pai = {}
    avulsas = []
    for categoria in categorias:
        item = {
            "valor": f"{categoria.empresa_id}:{categoria.codigo}",
            "codigo": categoria.codigo,
            "nome": categoria.descricao or categoria.codigo,
            "empresa": categoria.empresa.nome_fantasia,
        }
        if categoria.totalizadora or categoria.eh_conta_pai:
            pais.append(item)
            continue
        if categoria.categoria_superior:
            filhos_por_pai.setdefault(categoria.categoria_superior, []).append(item)
        else:
            avulsas.append(item)

    grupos = []
    for pai in pais:
        filhos = filhos_por_pai.pop(pai["codigo"], [])
        grupos.append({**pai, "filhos": filhos})

    for filhos in filhos_por_pai.values():
        avulsas.extend(filhos)
    if avulsas:
        grupos.append(
            {
                "valor": "",
                "codigo": "",
                "nome": "Sem grupo",
                "empresa": "",
                "filhos": avulsas,
            }
        )
    return grupos


def _regime_financeiro_valido(valor, padrao="caixa"):
    return valor if valor in REGIMES_FINANCEIROS else padrao


def _periodo_aprovacao_pagamentos(request):
    inicio = parse_date(request.GET.get("aprovacao_inicio", ""))
    fim = parse_date(request.GET.get("aprovacao_fim", ""))
    if not inicio and not fim:
        hoje = date.today()
        return hoje, hoje
    inicio = inicio or fim
    fim = fim or inicio
    if inicio > fim:
        inicio, fim = fim, inicio
    return inicio, fim


def _periodo_historico_aprovacao_pagamentos(request, periodo_inicio, periodo_fim):
    inicio = parse_date(request.GET.get("historico_inicio", ""))
    fim = parse_date(request.GET.get("historico_fim", ""))
    if not inicio and not fim:
        return periodo_inicio, periodo_fim
    inicio = inicio or fim
    fim = fim or inicio
    if inicio > fim:
        inicio, fim = fim, inicio
    return inicio, fim

def _filtros_exportacao_aprovacao_pagamentos(request, empresa):
    empresas = list(empresas_permitidas_no_grupo(request.user, empresa, "financeiro", "aprovacao-de-pagamentos"))
    empresas_selecionadas = _empresas_inicio_selecionadas(
        request,
        empresa,
        empresas,
    )
    empresas_consulta_ids = empresas_selecionadas or [
        str(item.pk) for item in empresas
    ]
    from apps.empresas.models import CategoriaOmie, ProjetoOmie

    projetos_opcoes = [
        {
            "valor": f"{projeto.empresa_id}:{projeto.codigo}",
            "nome": projeto.nome,
            "empresa": projeto.empresa.nome_fantasia,
        }
        for projeto in ProjetoOmie.objects.filter(
            empresa_id__in=empresas_consulta_ids,
            ativo_omie=True,
            inativo=False,
        ).select_related("empresa")
    ]
    categorias_opcoes = [
        {
            "valor": f"{categoria.empresa_id}:{categoria.codigo}",
            "nome": categoria.descricao or categoria.codigo,
            "empresa": categoria.empresa.nome_fantasia,
        }
        for categoria in CategoriaOmie.objects.filter(
            empresa_id__in=empresas_consulta_ids,
            ativo_omie=True,
            conta_inativa=False,
            nao_exibir=False,
        ).select_related("empresa")
    ]
    estado = request.session.get(
        f"filtros_dashboard:{empresa.pk}:financeiro:aprovacao-de-pagamentos",
        {},
    )
    projetos_selecionados = _valores_validos(
        estado.get("projetos", []),
        (item["valor"] for item in projetos_opcoes),
    )
    categorias_selecionadas = _valores_validos(
        estado.get("categorias", [item["valor"] for item in categorias_opcoes]),
        (item["valor"] for item in categorias_opcoes),
    )
    return {
        "empresas_ids": empresas_consulta_ids,
        "projetos": _valores_para_consulta(
            projetos_selecionados,
            projetos_opcoes,
        ),
        "categorias": _codigos_filtro_composto(
            _valores_para_consulta(
                categorias_selecionadas,
                categorias_opcoes,
            )
        ),
    }


def _resposta_excel_historico_aprovacao_pagamentos(dados):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Historico"
    headers = ["Empresa", "Fornecedor / categoria", "Previsao", "Valor", "Status"]
    worksheet.append(headers)

    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for pagamento in dados["historico_pagamentos"]:
        worksheet.append(
            [
                pagamento["empresa"],
                f"{pagamento['nome']}\n{pagamento['categoria']}",
                f"{pagamento['previsao_fmt']}\nVenc. {pagamento['vencimento_fmt']}",
                pagamento["valor_fmt"],
                pagamento["status"],
            ]
        )

    for row in worksheet.iter_rows(min_row=2):
        row[1].alignment = Alignment(wrap_text=True, vertical="top")
        row[2].alignment = Alignment(wrap_text=True, vertical="top")

    larguras = [24, 38, 22, 18, 18]
    for indice, largura in enumerate(larguras, start=1):
        worksheet.column_dimensions[get_column_letter(indice)].width = largura

    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    response = HttpResponse(
        stream.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    inicio = dados["historico_inicio_iso"]
    fim = dados["historico_fim_iso"]
    response["Content-Disposition"] = (
        f'attachment; filename="historico-aprovacao-pagamentos-{inicio}-{fim}.xlsx"'
    )
    return response


def _filtros_exportacao_faturamento(request, empresa):
    empresas = list(empresas_permitidas_no_grupo(request.user, empresa, "comercial", "faturamento"))
    empresas_selecionadas = _empresas_inicio_selecionadas(
        request,
        empresa,
        empresas,
    )
    empresas_consulta_ids = empresas_selecionadas or [
        str(item.pk) for item in empresas
    ]
    from apps.empresas.models import ProjetoOmie, VendedorOmie

    projetos_opcoes = [
        {
            "valor": f"{projeto.empresa_id}:{projeto.codigo}",
            "nome": projeto.nome,
            "empresa": projeto.empresa.nome_fantasia,
        }
        for projeto in ProjetoOmie.objects.filter(
            empresa_id__in=empresas_consulta_ids,
            ativo_omie=True,
            inativo=False,
        ).select_related("empresa")
    ]
    vendedores_opcoes = [
        {
            "valor": f"{vendedor.empresa_id}:{vendedor.codigo}",
            "nome": vendedor.nome or str(vendedor.codigo),
            "empresa": vendedor.empresa.nome_fantasia,
        }
        for vendedor in VendedorOmie.objects.filter(
            empresa_id__in=empresas_consulta_ids,
            ativo_omie=True,
            inativo=False,
        ).select_related("empresa")
    ]
    estado = request.session.get(
        f"filtros_dashboard:{empresa.pk}:comercial:faturamento",
        {},
    )
    if "_filtrar" in request.GET:
        projetos_selecionados = _valores_validos(
            request.GET.getlist("projeto"),
            (item["valor"] for item in projetos_opcoes),
        )
        vendedores_selecionados = _valores_validos(
            request.GET.getlist("vendedor"),
            (item["valor"] for item in vendedores_opcoes),
        )
        periodo = _valor_periodo_valido(request.GET.get("periodo", ""))
        data_inicio, data_fim = _datas_periodo_especifico(
            periodo,
            request.GET.get("data_inicio"),
            request.GET.get("data_fim"),
        )
    else:
        projetos_selecionados = _valores_validos(
            estado.get("projetos", []),
            (item["valor"] for item in projetos_opcoes),
        )
        vendedores_selecionados = _valores_validos(
            estado.get("vendedores", []),
            (item["valor"] for item in vendedores_opcoes),
        )
        estado_modulo = request.session.get(
            f"filtros_modulo:{empresa.pk}:comercial",
            {},
        )
        fonte_periodo = estado if estado.get("periodo") else estado_modulo
        periodo = _valor_periodo_valido(fonte_periodo.get("periodo") or "")
        data_inicio, data_fim = _datas_periodo_especifico(
            periodo,
            fonte_periodo.get("data_inicio"),
            fonte_periodo.get("data_fim"),
        )
    if periodo == "personalizado" and not data_inicio:
        periodo = _valor_periodo_valido("")
        data_inicio, data_fim = "", ""
    return {
        "empresas_ids": empresas_consulta_ids,
        "periodo": periodo,
        "data_inicio": data_inicio,
        "data_fim": data_fim,
        "projetos": _valores_para_consulta(
            projetos_selecionados,
            projetos_opcoes,
        ),
        "vendedores": _valores_para_consulta(
            vendedores_selecionados,
            vendedores_opcoes,
        ),
    }


def _resposta_excel_faturamento_produtos(linhas, periodo):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Faturamento"
    headers = [
        "Data de Emissao",
        "Cliente",
        "Numero da NF",
        "Total de Mercadoria",
        "Frete",
        "Total da Nota Fiscal",
    ]
    worksheet.append(headers)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for linha in linhas:
        worksheet.append(
            [
                linha["data_emissao_fmt"],
                linha["cliente"],
                linha["numero_nf"],
                float(linha["total_mercadoria"]),
                float(linha["frete"]),
                float(linha["total_nota"]),
            ]
        )

    for coluna in ("D", "E", "F"):
        for cell in worksheet[coluna][1:]:
            cell.number_format = '"R$" #,##0.00'
    larguras = [18, 36, 18, 22, 16, 22]
    for indice, largura in enumerate(larguras, start=1):
        worksheet.column_dimensions[get_column_letter(indice)].width = largura

    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    response = HttpResponse(
        stream.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    response["Content-Disposition"] = (
        f'attachment; filename="faturamento-produtos-{periodo}.xlsx"'
    )
    return response


def _resposta_excel_faturamento_servicos(linhas, periodo):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Servicos"
    headers = [
        "Data de Emissao",
        "Cliente",
        "Numero da NFS-e ou Recibo",
        "Total da Nota Fiscal",
    ]
    worksheet.append(headers)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for linha in linhas:
        worksheet.append(
            [
                linha["data_emissao_fmt"],
                linha["cliente"],
                linha["numero_documento"],
                float(linha["total_nota"]),
            ]
        )

    for cell in worksheet["D"][1:]:
        cell.number_format = '"R$" #,##0.00'
    larguras = [18, 36, 26, 22]
    for indice, largura in enumerate(larguras, start=1):
        worksheet.column_dimensions[get_column_letter(indice)].width = largura

    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    response = HttpResponse(
        stream.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    response["Content-Disposition"] = (
        f'attachment; filename="faturamento-servicos-{periodo}.xlsx"'
    )
    return response


def _totalizar_faturamento_produtos_linhas(linhas):
    total_mercadoria = sum(
        (linha["total_mercadoria"] for linha in linhas),
        Decimal("0"),
    )
    total_frete = sum((linha["frete"] for linha in linhas), Decimal("0"))
    total_nota = sum((linha["total_nota"] for linha in linhas), Decimal("0"))
    return {
        "total_mercadoria": total_mercadoria,
        "total_mercadoria_fmt": _formatar_moeda(total_mercadoria),
        "frete": total_frete,
        "frete_fmt": _formatar_moeda(total_frete),
        "total_nota": total_nota,
        "total_nota_fmt": _formatar_moeda(total_nota),
    }


def _totalizar_faturamento_servicos_linhas(linhas):
    total_nota = sum((linha["total_nota"] for linha in linhas), Decimal("0"))
    return {
        "total_nota": total_nota,
        "total_nota_fmt": _formatar_moeda(total_nota),
    }


def _filtros_exportacao_faturamento(request, empresa):
    empresas = list(empresas_permitidas_no_grupo(request.user, empresa, "comercial", "faturamento"))
    empresas_selecionadas = _empresas_inicio_selecionadas(
        request,
        empresa,
        empresas,
    )
    empresas_consulta_ids = empresas_selecionadas or [
        str(item.pk) for item in empresas
    ]
    from apps.empresas.models import ProjetoOmie, VendedorOmie

    projetos_opcoes = [
        {
            "valor": f"{projeto.empresa_id}:{projeto.codigo}",
            "nome": projeto.nome,
            "empresa": projeto.empresa.nome_fantasia,
        }
        for projeto in ProjetoOmie.objects.filter(
            empresa_id__in=empresas_consulta_ids,
            ativo_omie=True,
            inativo=False,
        ).select_related("empresa")
    ]
    vendedores_opcoes = [
        {
            "valor": f"{vendedor.empresa_id}:{vendedor.codigo}",
            "nome": vendedor.nome or str(vendedor.codigo),
            "empresa": vendedor.empresa.nome_fantasia,
        }
        for vendedor in VendedorOmie.objects.filter(
            empresa_id__in=empresas_consulta_ids,
            ativo_omie=True,
            inativo=False,
        ).select_related("empresa")
    ]
    estado = request.session.get(
        f"filtros_dashboard:{empresa.pk}:comercial:faturamento",
        {},
    )
    if "_filtrar" in request.GET:
        projetos_selecionados = _valores_validos(
            request.GET.getlist("projeto"),
            (item["valor"] for item in projetos_opcoes),
        )
        vendedores_selecionados = _valores_validos(
            request.GET.getlist("vendedor"),
            (item["valor"] for item in vendedores_opcoes),
        )
        periodo = _valor_periodo_valido(request.GET.get("periodo", ""))
        data_inicio, data_fim = _datas_periodo_especifico(
            periodo,
            request.GET.get("data_inicio"),
            request.GET.get("data_fim"),
        )
    else:
        projetos_selecionados = _valores_validos(
            estado.get("projetos", []),
            (item["valor"] for item in projetos_opcoes),
        )
        vendedores_selecionados = _valores_validos(
            estado.get("vendedores", []),
            (item["valor"] for item in vendedores_opcoes),
        )
        estado_modulo = request.session.get(
            f"filtros_modulo:{empresa.pk}:comercial",
            {},
        )
        fonte_periodo = estado if estado.get("periodo") else estado_modulo
        periodo = _valor_periodo_valido(fonte_periodo.get("periodo") or "")
        data_inicio, data_fim = _datas_periodo_especifico(
            periodo,
            fonte_periodo.get("data_inicio"),
            fonte_periodo.get("data_fim"),
        )
    if periodo == "personalizado" and not data_inicio:
        periodo = _valor_periodo_valido("")
        data_inicio, data_fim = "", ""
    return {
        "empresas_ids": empresas_consulta_ids,
        "periodo": periodo,
        "data_inicio": data_inicio,
        "data_fim": data_fim,
        "projetos": _valores_para_consulta(
            projetos_selecionados,
            projetos_opcoes,
        ),
        "vendedores": _valores_para_consulta(
            vendedores_selecionados,
            vendedores_opcoes,
        ),
    }


def _resposta_excel_faturamento_produtos(linhas, periodo):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Faturamento"
    headers = [
        "Data de Emissao",
        "Cliente",
        "Numero da NF",
        "Total de Mercadoria",
        "Frete",
        "Total da Nota Fiscal",
    ]
    worksheet.append(headers)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for linha in linhas:
        worksheet.append(
            [
                linha["data_emissao_fmt"],
                linha["cliente"],
                linha["numero_nf"],
                float(linha["total_mercadoria"]),
                float(linha["frete"]),
                float(linha["total_nota"]),
            ]
        )

    for coluna in ("D", "E", "F"):
        for cell in worksheet[coluna][1:]:
            cell.number_format = '"R$" #,##0.00'
    larguras = [18, 36, 18, 22, 16, 22]
    for indice, largura in enumerate(larguras, start=1):
        worksheet.column_dimensions[get_column_letter(indice)].width = largura

    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    response = HttpResponse(
        stream.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    response["Content-Disposition"] = (
        f'attachment; filename="faturamento-produtos-{periodo}.xlsx"'
    )
    return response


def _resposta_excel_faturamento_servicos(linhas, periodo):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Servicos"
    headers = [
        "Data de Emissao",
        "Cliente",
        "Numero da NFS-e ou Recibo",
        "Total da Nota Fiscal",
    ]
    worksheet.append(headers)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for linha in linhas:
        worksheet.append(
            [
                linha["data_emissao_fmt"],
                linha["cliente"],
                linha["numero_documento"],
                float(linha["total_nota"]),
            ]
        )

    for cell in worksheet["D"][1:]:
        cell.number_format = '"R$" #,##0.00'
    larguras = [18, 36, 26, 22]
    for indice, largura in enumerate(larguras, start=1):
        worksheet.column_dimensions[get_column_letter(indice)].width = largura

    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    response = HttpResponse(
        stream.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    response["Content-Disposition"] = (
        f'attachment; filename="faturamento-servicos-{periodo}.xlsx"'
    )
    return response


def _chave_empresas_inicio(empresa):
    return f"filtros_inicio:{empresa.pk}:empresas"


def _empresas_inicio_selecionadas(request, empresa, empresas):
    return _valores_validos(
        request.session.get(_chave_empresas_inicio(empresa), [str(empresa.pk)]),
        (str(item.pk) for item in empresas),
    )


def _ultima_atualizacao_omie(empresa):
    sincronizacao = (
        SincronizacaoOmie.objects.filter(
            empresa=empresa,
            status=SincronizacaoOmie.Status.CONCLUIDA,
            finalizada_em__isnull=False,
        )
        .order_by("-finalizada_em")
        .first()
    )
    if not sincronizacao:
        return ""
    return timezone.localtime(sincronizacao.finalizada_em).strftime("%d/%m/%Y %H:%M")


def _contexto_base(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    areas = areas_habilitadas()
    return {
        "empresa": empresa,
        "areas": areas_permitidas_usuario(request.user, empresa, areas),
        "pode_administrar_empresa": usuario_admin_empresa(request.user, empresa),
        "pode_ver_parametros": usuario_gestor_empresa(request.user, empresa),
        "ultima_atualizacao_omie": _ultima_atualizacao_omie(empresa),
    }


@login_required
def home(request, empresa_slug):
    contexto = _contexto_base(request, empresa_slug)
    empresa = contexto["empresa"]
    empresas = list(empresas_permitidas_no_grupo(request.user, empresa))

    if "limpar_filtros" in request.GET:
        empresas_selecionadas = [str(item.pk) for item in empresas]
        request.session[_chave_empresas_inicio(empresa)] = empresas_selecionadas
    elif "_filtrar_empresas" in request.GET:
        empresas_selecionadas = _valores_validos(
            request.GET.getlist("empresa"),
            (str(item.pk) for item in empresas),
        )
        request.session[_chave_empresas_inicio(empresa)] = empresas_selecionadas
    else:
        empresas_selecionadas = _empresas_inicio_selecionadas(
            request,
            empresa,
            empresas,
        )

    contexto.update(
        {
            "empresas_filtro": empresas,
            "empresas_selecionadas": empresas_selecionadas,
        }
    )
    return render(
        request,
        "dashboards/home.html",
        contexto,
    )

@login_required
def area(request, empresa_slug, area_slug):
    area_atual = areas_habilitadas().get(area_slug)
    contexto = _contexto_base(request, empresa_slug)
    empresa = contexto["empresa"]
    if area_atual is None or not usuario_pode_acessar_area(
        request.user,
        empresa,
        area_slug,
    ):
        raise Http404("Area de dashboards nao encontrada.")
    contexto.update(
        {
            "area_slug": area_slug,
            "area_atual": {
                **area_atual,
                "dashboards": dashboards_permitidos_usuario(
                    request.user,
                    empresa,
                    area_slug,
                    area_atual["dashboards"],
                ),
            },
        }
    )
    return render(request, "dashboards/area.html", contexto)

@login_required
def dashboard(request, empresa_slug, area_slug, dashboard_slug):
    area_atual = areas_habilitadas().get(area_slug)
    if area_atual is None:
        raise Http404("Área de dashboards não encontrada.")

    dashboard_atual = next(
        (
            item
            for item in area_atual["dashboards"]
            if item["slug"] == dashboard_slug
        ),
        None,
    )
    contexto = _contexto_base(request, empresa_slug)
    empresa = contexto["empresa"]
    if dashboard_atual is None or not usuario_pode_acessar_dashboard(
        request.user,
        empresa,
        area_slug,
        dashboard_slug,
    ):
        raise Http404("Dashboard nao encontrado.")

    empresas = list(empresas_permitidas_no_grupo(request.user, empresa, area_slug, dashboard_slug))
    chave_dashboard = (
        f"filtros_dashboard:{empresa.pk}:{area_slug}:{dashboard_slug}"
    )
    chave_modulo = f"filtros_modulo:{empresa.pk}:{area_slug}"
    estado = request.session.get(chave_dashboard, {})
    estado_modulo = request.session.get(chave_modulo, {})
    filtros_modulo_ativos = compartilhamento_ativo(estado_modulo)
    estado = herdar_filtros(estado, estado_modulo, area_slug, dashboard_slug)
    periodo_compartilhado = estado_modulo.get("periodo") if filtros_modulo_ativos else None
    regime_padrao = "competencia" if area_slug == "financeiro" and dashboard_slug == "dre-gerencial" else "caixa"
    # Older sessions saved an implicit cash default on any filter submission.
    # Only a deliberate regime selection after this change overrides the DRE default.
    regime_salvo = estado.get("regime_financeiro", "") if estado.get("regime_financeiro_definido") or regime_padrao == "caixa" else ""
    regime_definido = bool(estado.get("regime_financeiro_definido"))

    empresas_selecionadas = _empresas_inicio_selecionadas(
        request,
        empresa,
        empresas,
    )

    empresas_consulta_ids = empresas_selecionadas or [
        str(item.pk) for item in empresas
    ]
    from apps.empresas.models import (
        CategoriaOmie,
        DepartamentoOmie,
        ProdutoOmie,
        ProjetoOmie,
        VendedorOmie,
    )

    projetos = ProjetoOmie.objects.filter(
        empresa_id__in=empresas_consulta_ids,
        ativo_omie=True,
        inativo=False,
    ).select_related("empresa")
    departamentos = DepartamentoOmie.objects.filter(
        empresa_id__in=empresas_consulta_ids,
        ativo_omie=True,
        inativo=False,
    ).select_related("empresa")
    vendedores = VendedorOmie.objects.filter(
        empresa_id__in=empresas_consulta_ids,
        ativo_omie=True,
        inativo=False,
    ).select_related("empresa")
    categorias = CategoriaOmie.objects.none()
    if area_slug == "financeiro":
        categorias = CategoriaOmie.objects.filter(
            empresa_id__in=empresas_consulta_ids,
            ativo_omie=True,
            conta_inativa=False,
            nao_exibir=False,
        ).select_related("empresa")
    produtos_familias = ProdutoOmie.objects.none()
    if area_slug == "comercial" and dashboard_slug == "margem-e-rentabilidade":
        produtos_familias = ProdutoOmie.objects.filter(
            empresa_id__in=empresas_consulta_ids,
            ativo_omie=True,
        ).exclude(codigo_familia__isnull=True).exclude(
            descricao_familia__isnull=True
        ).select_related("empresa")

    projetos_opcoes = [
        {
            "valor": f"{projeto.empresa_id}:{projeto.codigo}",
            "nome": projeto.nome,
            "empresa": projeto.empresa.nome_fantasia,
        }
        for projeto in projetos
    ]
    departamentos_opcoes = [
        {
            "valor": f"{departamento.empresa_id}:{departamento.codigo}",
            "nome": departamento.descricao,
            "empresa": departamento.empresa.nome_fantasia,
        }
        for departamento in departamentos
    ]
    vendedores_opcoes = [
        {
            "valor": f"{vendedor.empresa_id}:{vendedor.codigo}",
            "nome": vendedor.nome or str(vendedor.codigo),
            "empresa": vendedor.empresa.nome_fantasia,
        }
        for vendedor in vendedores
    ]
    tipos_faturamento_opcoes = [
        {"valor": valor, "nome": rotulo, "empresa": ""}
        for valor, rotulo in TIPOS_FATURAMENTO.items()
    ]
    categorias_opcoes = [
        {
            "valor": f"{categoria.empresa_id}:{categoria.codigo}",
            "nome": categoria.descricao or categoria.codigo,
            "empresa": categoria.empresa.nome_fantasia,
        }
        for categoria in categorias
    ]
    familias_produtos_opcoes = []
    familias_produtos_vistas = set()
    for produto in produtos_familias:
        codigo_familia = str(produto.codigo_familia or "").strip()
        descricao_familia = str(produto.descricao_familia or "").strip()
        if not codigo_familia or not descricao_familia:
            continue
        chave = (produto.empresa_id, codigo_familia)
        if chave in familias_produtos_vistas:
            continue
        familias_produtos_vistas.add(chave)
        familias_produtos_opcoes.append(
            {
                "valor": f"{produto.empresa_id}:{codigo_familia}",
                "nome": descricao_familia,
                "empresa": produto.empresa.nome_fantasia,
            }
        )
    categorias_arvore = _categorias_em_arvore(categorias)

    if "limpar_filtros" in request.GET:
        projetos_selecionados = [item["valor"] for item in projetos_opcoes]
        departamentos_selecionados = [
            item["valor"] for item in departamentos_opcoes
        ]
        vendedores_selecionados = [item["valor"] for item in vendedores_opcoes]
        categorias_selecionadas = [item["valor"] for item in categorias_opcoes]
        familias_produtos_selecionadas = [
            item["valor"] for item in familias_produtos_opcoes
        ]
        tipos_faturamento_selecionados = TIPOS_FATURAMENTO_PADRAO[:]
        budget_dimensao = "produto"
        curva_abc_tipo = TIPO_CURVA_ESTOQUE
        curva_abc_limites = limites_curva_abc_validos()
        periodo_selecionado = f"ano-{date.today().year}"
        regime_financeiro = regime_padrao
        regime_definido = False
        data_inicio, data_fim = "", ""
        estado = {
            "periodo": periodo_selecionado,
            "regime_financeiro": regime_financeiro,
            "regime_financeiro_definido": regime_definido,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "projetos": projetos_selecionados,
            "departamentos": departamentos_selecionados,
            "vendedores": vendedores_selecionados,
            "categorias": categorias_selecionadas,
            "familias_produtos": familias_produtos_selecionadas,
            "tipos_faturamento": tipos_faturamento_selecionados,
            "budget_dimensao": budget_dimensao,
            "curva_abc_tipo": curva_abc_tipo,
            "curva_abc_classe_a": str(curva_abc_limites["A"]),
            "curva_abc_classe_b": str(curva_abc_limites["B"]),
        }
        request.session[chave_dashboard] = estado
    elif "_filtrar" in request.GET:
        projetos_selecionados = _valores_validos(
            request.GET.getlist("projeto"),
            (item["valor"] for item in projetos_opcoes),
        )
        departamentos_selecionados = _valores_validos(
            request.GET.getlist("departamento"),
            (item["valor"] for item in departamentos_opcoes),
        )
        vendedores_selecionados = _valores_validos(
            request.GET.getlist("vendedor"),
            (item["valor"] for item in vendedores_opcoes),
        )
        categorias_selecionadas = _valores_validos(
            request.GET.getlist("categoria"),
            (item["valor"] for item in categorias_opcoes),
        )
        familias_produtos_selecionadas = _valores_validos(
            request.GET.getlist("familia_produto"),
            (item["valor"] for item in familias_produtos_opcoes),
        )
        tipos_faturamento_selecionados = _valores_validos(
            request.GET.getlist("tipo_faturamento"),
            TIPOS_FATURAMENTO.keys(),
        ) or TIPOS_FATURAMENTO_PADRAO[:]
        budget_dimensao = request.GET.get("budget_dimensao", "")
        curva_abc_tipo = tipo_curva_abc_valido(request.GET.get("curva_abc_tipo", ""))
        curva_abc_limites = limites_curva_abc_validos(
            request.GET.get("abc_classe_a"),
            request.GET.get("abc_classe_b"),
        )
        periodo_selecionado = _valor_periodo_valido(
            request.GET.get("periodo", "")
        )
        regime_financeiro = _regime_financeiro_valido(
            request.GET.get("regime_financeiro", regime_salvo), regime_padrao,
        )
        regime_definido = regime_definido or request.GET.get("regime_financeiro") in REGIMES_FINANCEIROS
        data_inicio, data_fim = _datas_periodo_especifico(
            periodo_selecionado,
            request.GET.get("data_inicio"),
            request.GET.get("data_fim"),
        )
        if periodo_selecionado == "personalizado" and not data_inicio:
            periodo_selecionado = _valor_periodo_valido("")
        estado = {
            "periodo": periodo_selecionado,
            "regime_financeiro": regime_financeiro,
            "regime_financeiro_definido": regime_definido,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "projetos": projetos_selecionados,
            "departamentos": departamentos_selecionados,
            "vendedores": vendedores_selecionados,
            "categorias": categorias_selecionadas,
            "familias_produtos": familias_produtos_selecionadas,
            "tipos_faturamento": tipos_faturamento_selecionados,
            "budget_dimensao": budget_dimensao,
            "curva_abc_tipo": curva_abc_tipo,
            "curva_abc_classe_a": str(curva_abc_limites["A"]),
            "curva_abc_classe_b": str(curva_abc_limites["B"]),
        }
        request.session[chave_dashboard] = estado
    else:
        projetos_selecionados = _valores_validos(
            estado.get("projetos", []),
            (item["valor"] for item in projetos_opcoes),
        )
        departamentos_selecionados = _valores_validos(
            estado.get("departamentos", []),
            (item["valor"] for item in departamentos_opcoes),
        )
        vendedores_selecionados = _valores_validos(
            estado.get("vendedores", []),
            (item["valor"] for item in vendedores_opcoes),
        )
        categorias_selecionadas = _valores_validos(
            estado.get("categorias", [item["valor"] for item in categorias_opcoes]),
            (item["valor"] for item in categorias_opcoes),
        )
        familias_produtos_selecionadas = _valores_validos(
            estado.get(
                "familias_produtos",
                [item["valor"] for item in familias_produtos_opcoes],
            ),
            (item["valor"] for item in familias_produtos_opcoes),
        )
        tipos_faturamento_selecionados = _valores_validos(
            estado.get("tipos_faturamento", TIPOS_FATURAMENTO_PADRAO[:]),
            TIPOS_FATURAMENTO.keys(),
        ) or TIPOS_FATURAMENTO_PADRAO[:]
        budget_dimensao = estado.get("budget_dimensao", "")
        curva_abc_tipo = tipo_curva_abc_valido(
            estado.get("curva_abc_tipo", TIPO_CURVA_ESTOQUE)
        )
        curva_abc_limites = limites_curva_abc_validos(
            estado.get("curva_abc_classe_a"),
            estado.get("curva_abc_classe_b"),
        )
        fonte_periodo = estado if estado.get("periodo") else (estado_modulo if filtros_modulo_ativos else {})
        periodo_selecionado = _valor_periodo_valido(
            fonte_periodo.get("periodo") or periodo_compartilhado or ""
        )
        regime_financeiro = _regime_financeiro_valido(
            regime_salvo, regime_padrao,
        )
        data_inicio, data_fim = _datas_periodo_especifico(
            periodo_selecionado,
            fonte_periodo.get("data_inicio"),
            fonte_periodo.get("data_fim"),
        )
        if periodo_selecionado == "personalizado" and not data_inicio:
            periodo_selecionado = _valor_periodo_valido("")

    projetos_consulta = _valores_para_consulta(
        projetos_selecionados,
        projetos_opcoes,
    )
    vendedores_consulta = _valores_para_consulta(
        vendedores_selecionados,
        vendedores_opcoes,
    )
    tipos_faturamento_consulta = tipos_faturamento_selecionados or TIPOS_FATURAMENTO_PADRAO[:]
    categorias_consulta = _codigos_filtro_composto(
        _valores_para_consulta(
            categorias_selecionadas,
            categorias_opcoes,
        )
    )
    familias_produtos_consulta = _valores_para_consulta(
        familias_produtos_selecionadas,
        familias_produtos_opcoes,
    )
    departamentos_consulta = _codigos_filtro_composto(
        _valores_para_consulta(
            departamentos_selecionados,
            departamentos_opcoes,
        )
    )

    aplicar_filtros = any(k in request.GET for k in ("_filtrar", "limpar_filtros", "compartilhar_periodo"))
    if aplicar_filtros:
        if request.GET.get("usar_modulo") in {"0", "1"}:
            filtros_modulo_ativos = request.GET["usar_modulo"] == "1"
        if "compartilhar_periodo" in request.GET:
            filtros_modulo_ativos = True
        estado_modulo = {**estado_modulo, "ativo": filtros_modulo_ativos}
        if filtros_modulo_ativos:
            campos_origem = campos_compartilhados(area_slug, dashboard_slug)
            valores_origem = {**estado, "periodo": periodo_selecionado, "data_inicio": data_inicio, "data_fim": data_fim}
            estado_modulo.update({k: valores_origem[k] for k in campos_origem if k in valores_origem})
            for destino in area_atual["dashboards"]:
                slug_destino = destino["slug"]
                if not usuario_pode_acessar_dashboard(request.user, empresa, area_slug, slug_destino):
                    continue
                chave_destino = f"filtros_dashboard:{empresa.pk}:{area_slug}:{slug_destino}"
                filtros_destino = dict(request.session.get(chave_destino, {}))
                campos_destino = campos_compartilhados(area_slug, slug_destino)
                filtros_destino.update({k: estado_modulo[k] for k in campos_destino if k in estado_modulo})
                request.session[chave_destino] = filtros_destino
        request.session[chave_modulo] = estado_modulo
    periodo_foi_compartilhado = aplicar_filtros and filtros_modulo_ativos

    contexto.update(
        {
            "area_slug": area_slug,
            "area_atual": area_atual,
            "dashboard_slug": dashboard_slug,
            "dashboard_atual": dashboard_atual,
            "periodos": _periodos_disponiveis(periodo_selecionado),
            "periodo_selecionado": periodo_selecionado,
            "periodo_rotulo": _rotulo_periodo(
                periodo_selecionado,
                data_inicio,
                data_fim,
            ),
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "regime_financeiro": regime_financeiro,
            "regime_financeiro_rotulo": REGIMES_FINANCEIROS[regime_financeiro],
            "regimes_financeiros": REGIMES_FINANCEIROS,
            "periodo_foi_compartilhado": periodo_foi_compartilhado,
            "filtros_modulo_ativos": filtros_modulo_ativos,
            "periodo_compartilhado": (
                filtros_modulo_ativos and request.session.get(chave_modulo, {}).get("periodo")
                == periodo_selecionado
                and (
                    periodo_selecionado != "personalizado"
                    or (
                        request.session.get(chave_modulo, {}).get("data_inicio")
                        == data_inicio
                        and request.session.get(chave_modulo, {}).get("data_fim")
                        == data_fim
                    )
                )
            ),
            "projetos": projetos_opcoes,
            "projetos_selecionados": projetos_selecionados,
            "departamentos": departamentos_opcoes,
            "departamentos_selecionados": departamentos_selecionados,
            "vendedores": vendedores_opcoes,
            "vendedores_selecionados": vendedores_selecionados,
            "categorias_arvore": categorias_arvore,
            "categorias_total": len(categorias_opcoes),
            "categorias_selecionadas": categorias_selecionadas,
            "familias_produtos": familias_produtos_opcoes,
            "familias_produtos_selecionadas": familias_produtos_selecionadas,
            "tipos_faturamento": tipos_faturamento_opcoes,
            "tipos_faturamento_selecionados": tipos_faturamento_selecionados,
            "budget_dimensao": budget_dimensao,
            "curva_abc_tipo": curva_abc_tipo,
            "curva_abc_limites": curva_abc_limites,
            "empresas_filtro": empresas,
            "empresas_selecionadas": empresas_selecionadas,
        }
    )
    if area_slug in {"compras", "financeiro"} and dashboard_slug == "budget":
        contexto["budget_parametros_url"] = reverse("dashboards:budget_financeiro" if area_slug == "financeiro" else "dashboards:budget", kwargs={"empresa_slug": empresa.slug})
        contexto["budget"] = budget_compras(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            budget_dimensao,
            area_slug=area_slug,
            projetos=projetos_consulta if area_slug == "financeiro" else None,
            departamentos=_valores_para_consulta(departamentos_selecionados, departamentos_opcoes) if area_slug == "financeiro" else None,
            categorias=_valores_para_consulta(categorias_selecionadas, categorias_opcoes) if area_slug == "financeiro" else None,
        )
    if area_slug == "financeiro" and dashboard_slug == "budget":
        from .budget_views import token_detalhes
        from .budget_notifications import verificar_budget_com_seguranca
        contexto["budget_detalhes_url"] = reverse("dashboards:budget_detalhes", args=[empresa.slug])
        contexto["budget_detalhes_token"] = token_detalhes(
            request.user, empresa, contexto["budget"], empresas_consulta_ids, projetos_consulta,
            _valores_para_consulta(departamentos_selecionados, departamentos_opcoes),
            _valores_para_consulta(categorias_selecionadas, categorias_opcoes),
        )
        # Canonical configured periods, independent of personal dashboard filters.
        for empresa_budget in empresas:
            if str(empresa_budget.pk) in {str(i) for i in empresas_consulta_ids}:
                verificar_budget_com_seguranca(empresa_budget)
    if area_slug == "compras" and dashboard_slug == "score-de-fornecedor":
        contexto["score_fornecedor"] = score_fornecedores_compras(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
        )
    if area_slug == "compras" and dashboard_slug == "curva-abc":
        contexto["curva_abc_fornecedores"] = curva_abc_fornecedores_compras(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
        )
    if area_slug == "compras" and dashboard_slug == "analise-preco-saving":
        contexto["analise_preco_saving"] = analise_preco_saving_compras(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
        )
    if area_slug == "comercial" and dashboard_slug == "faturamento":
        contexto["faturamento"] = faturamento_comercial(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            tipos_faturamento_consulta,
            vendedores_consulta,
        )
        faturamento_produtos_linhas = linhas_excel_faturamento_produtos(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            vendedores_consulta,
        )
        faturamento_servicos_linhas = linhas_excel_faturamento_servicos(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            vendedores_consulta,
        )
        contexto["faturamento_produtos_linhas"] = faturamento_produtos_linhas
        contexto["faturamento_servicos_linhas"] = faturamento_servicos_linhas
        contexto["faturamento_produtos_totais"] = (
            _totalizar_faturamento_produtos_linhas(faturamento_produtos_linhas)
        )
        contexto["faturamento_servicos_totais"] = (
            _totalizar_faturamento_servicos_linhas(faturamento_servicos_linhas)
        )
    if area_slug == "comercial" and dashboard_slug == "desempenho-de-vendedores":
        contexto["desempenho_vendedores"] = desempenho_vendedores(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            vendedores_consulta,
        )
    if area_slug == "comercial" and dashboard_slug == "analise-de-clientes":
        contexto["analise_clientes"] = analise_clientes_comercial(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
        )
    if area_slug == "comercial" and dashboard_slug == "margem-e-rentabilidade":
        contexto["margem_rentabilidade"] = margem_rentabilidade_comercial(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            familias_selecionadas=familias_produtos_consulta,
        )
    if area_slug == "financeiro" and dashboard_slug in {"contas-a-pagar", "contas-a-receber"}:
        dados = carteira_financeira(
            empresa, "pagar" if dashboard_slug == "contas-a-pagar" else "receber",
            periodo_selecionado, data_inicio, data_fim, empresas_consulta_ids,
            projetos=projetos_consulta,
            departamentos=_valores_para_consulta(departamentos_selecionados, departamentos_opcoes),
            categorias=_valores_para_consulta(categorias_selecionadas, categorias_opcoes),
        )
        contexto["titulos_financeiros"] = dados
        if dashboard_slug == "contas-a-pagar" and pode_cadastrar_conta_local(request.user, empresa):
            contexto["pode_cadastrar_conta_local"] = True
            contexto["contas_locais_quantidade"] = contas_locais_visiveis(request.user, empresa).count()
    if area_slug == "financeiro" and dashboard_slug == "dre-gerencial":
        contexto["dre_gerencial"] = dre_gerencial(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            regime_financeiro,
            categorias_consulta,
        )
    if area_slug == "financeiro" and dashboard_slug == "visao-geral":
        contexto["visao_geral"] = visao_geral_financeira(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            regime_financeiro,
            categorias_consulta,
        )
    if area_slug == "financeiro" and dashboard_slug == "fluxo-de-caixa":
        contexto["fluxo_caixa"] = fluxo_de_caixa(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            categorias_consulta,
        )
    if area_slug == "financeiro" and dashboard_slug == "inadimplencia":
        contexto["inadimplencia"] = inadimplencia(
            empresa,
            periodo_selecionado,
            data_inicio,
            data_fim,
            empresas_consulta_ids,
            projetos_consulta,
            categorias_consulta,
        )
    if area_slug == "financeiro" and dashboard_slug == "aprovacao-de-pagamentos":
        aprovacao_inicio, aprovacao_fim = _periodo_aprovacao_pagamentos(request)
        historico_inicio, historico_fim = _periodo_historico_aprovacao_pagamentos(
            request,
            aprovacao_inicio,
            aprovacao_fim,
        )
        aprovacao_modal = request.GET.get("modal", "")
        if aprovacao_modal not in {"pagamentos", "recebimentos", "historico"}:
            aprovacao_modal = ""
        contexto["aprovacao_pagamentos"] = painel_aprovacao_pagamentos(
            empresa=empresa,
            empresas_ids=empresas_consulta_ids,
            projetos_selecionados=projetos_consulta,
            categorias_selecionadas=categorias_consulta,
            periodo_inicio=aprovacao_inicio,
            periodo_fim=aprovacao_fim,
            historico_inicio=historico_inicio,
            historico_fim=historico_fim,
            abrir_modal=aprovacao_modal,
        )
    if area_slug == "estoque" and dashboard_slug == "kardex":
        contexto["kardex"] = kardex_estoque(
            empresa,
            empresas_consulta_ids,
        )
    if area_slug == "estoque" and dashboard_slug == "curva-abc":
        contexto["curva_abc_produtos"] = curva_abc_produtos_estoque(
            empresa,
            empresas_consulta_ids,
            periodo_selecionado,
            data_inicio,
            data_fim,
            projetos_consulta,
            departamentos_consulta,
            curva_abc_tipo,
            curva_abc_limites,
        )
    if area_slug == "estoque" and dashboard_slug == "ruptura-de-estoque":
        contexto["ruptura_estoque"] = ruptura_estoque(
            empresa,
            empresas_consulta_ids,
            pedidos_estado=_ruptura_pedidos_estado(request, empresa),
        )
    return render(request, "dashboards/dashboard.html", contexto)


@login_required
def fluxo_caixa_horizontal(request, empresa_slug):
    contexto = _contexto_base(request, empresa_slug)
    empresa = contexto["empresa"]
    if not usuario_pode_acessar_dashboard(
        request.user,
        empresa,
        "financeiro",
        "fluxo-de-caixa",
    ):
        raise Http404("Dashboard nao encontrado.")

    empresas = list(empresas_permitidas_no_grupo(request.user, empresa, "financeiro", "fluxo-de-caixa"))
    empresas_selecionadas = _empresas_inicio_selecionadas(
        request,
        empresa,
        empresas,
    )
    empresas_consulta_ids = empresas_selecionadas or [
        str(item.pk) for item in empresas
    ]
    chave_dashboard = f"filtros_dashboard:{empresa.pk}:financeiro:fluxo-de-caixa"
    estado = request.session.get(chave_dashboard, {})

    from apps.empresas.models import ProjetoOmie

    projetos = ProjetoOmie.objects.filter(
        empresa_id__in=empresas_consulta_ids,
        ativo_omie=True,
        inativo=False,
    ).select_related("empresa")
    projetos_opcoes = [
        {
            "valor": f"{projeto.empresa_id}:{projeto.codigo}",
            "nome": projeto.nome,
            "empresa": projeto.empresa.nome_fantasia,
        }
        for projeto in projetos
    ]
    if request.GET.getlist("projeto"):
        projetos_selecionados = _valores_validos(
            request.GET.getlist("projeto"),
            (item["valor"] for item in projetos_opcoes),
        )
    else:
        projetos_selecionados = _valores_validos(
            estado.get("projetos", []),
            (item["valor"] for item in projetos_opcoes),
        )
    projetos_consulta = _valores_para_consulta(
        projetos_selecionados,
        projetos_opcoes,
    )

    hoje = date.today()
    modo = request.GET.get("modo") or "diario"
    if modo not in {"diario", "semanal", "anual"}:
        modo = "diario"
    try:
        ano_selecionado = int(request.GET.get("ano") or hoje.year)
    except (TypeError, ValueError):
        ano_selecionado = hoje.year
    ano_selecionado = min(max(ano_selecionado, hoje.year - 5), hoje.year + 1)
    try:
        mes_selecionado = int(request.GET.get("mes") or hoje.month)
    except (TypeError, ValueError):
        mes_selecionado = hoje.month
    mes_selecionado = min(max(mes_selecionado, 1), 12)
    if modo == "anual":
        periodo_selecionado = f"ano-{ano_selecionado}"
        data_inicio, data_fim = "", ""
    else:
        periodo_selecionado = f"mes-{ano_selecionado}-{mes_selecionado:02d}"
        data_inicio, data_fim = "", ""
    anos_filtro = list(range(hoje.year + 1, hoje.year - 6, -1))
    meses_filtro = [
        {"valor": indice, "nome": nome}
        for indice, nome in enumerate(
            (
                "Janeiro",
                "Fevereiro",
                "Marco",
                "Abril",
                "Maio",
                "Junho",
                "Julho",
                "Agosto",
                "Setembro",
                "Outubro",
                "Novembro",
                "Dezembro",
            ),
            start=1,
        )
    ]

    contexto.update(
        {
            "area_slug": "financeiro",
            "area_atual": AREAS["financeiro"],
            "dashboard_slug": "fluxo-de-caixa-horizontal",
            "dashboard_atual": {
                "titulo": "Fluxo de caixa horizontal",
                "descricao": "Pagamentos e recebimentos por periodo.",
            },
            "periodo_rotulo": _rotulo_periodo(
                periodo_selecionado,
                data_inicio,
                data_fim,
            ),
            "modo_horizontal": modo,
            "ano_horizontal": ano_selecionado,
            "mes_horizontal": mes_selecionado,
            "anos_horizontal": anos_filtro,
            "meses_horizontal": meses_filtro,
            "fluxo_horizontal": fluxo_de_caixa_horizontal(
                empresa,
                periodo_selecionado,
                data_inicio,
                data_fim,
                empresas_consulta_ids,
                projetos_consulta,
                modo,
            ),
        }
    )
    return render(request, "dashboards/fluxo_caixa_horizontal.html", contexto)


@login_required
@require_POST
def salvar_aprovacao_pagamentos(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    if not settings.ENABLE_PAYMENT_APPROVAL_DASHBOARD:
        raise Http404("Dashboard nao encontrado.")
    if not usuario_pode_acessar_dashboard(
        request.user,
        empresa,
        "financeiro",
        "aprovacao-de-pagamentos",
    ):
        raise Http404("Dashboard nao encontrado.")

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse(
            {"sucesso": False, "erros": [{"erro": "Payload invalido."}]},
            status=400,
        )

    itens = payload.get("itens")
    if not isinstance(itens, list):
        return JsonResponse(
            {"sucesso": False, "erros": [{"erro": "Lista de itens invalida."}]},
            status=400,
        )

    resultado = salvar_aprovacoes_pagamentos(empresa, request.user, itens)
    return JsonResponse(resultado, status=200 if resultado["sucesso"] else 207)


@login_required
@require_POST
def salvar_fornecedor_ruptura(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    if not usuario_pode_acessar_dashboard(
        request.user,
        empresa,
        "estoque",
        "ruptura-de-estoque",
    ):
        raise Http404("Dashboard nao encontrado.")

    payload = _json_body(request)
    if not isinstance(payload, dict):
        return JsonResponse({"sucesso": False, "erro": "Payload invalido."}, status=400)

    produto_chave = str(payload.get("produto_chave") or "").strip()
    fornecedor_codigo = str(payload.get("fornecedor_codigo") or "").strip()
    fornecedor_nome = str(payload.get("fornecedor_nome") or "").strip()
    if not produto_chave or not fornecedor_codigo:
        return JsonResponse(
            {"sucesso": False, "erro": "Selecione um fornecedor valido."},
            status=400,
        )

    pedidos = _ruptura_pedidos_estado(request, empresa).copy()
    pedidos[produto_chave] = {
        "status": "salvo",
        "supplier_code": fornecedor_codigo,
        "supplier_name": fornecedor_nome or "Fornecedor selecionado",
        "product_name": str(payload.get("produto_nome") or ""),
        "product_code": str(payload.get("produto_codigo") or ""),
        "omie_product_code": str(payload.get("codigo_produto_omie") or ""),
        "quantity": str(_decimal_payload(payload.get("quantidade"))),
        "unit": str(payload.get("unidade") or "UN"),
        "unit_price": str(_decimal_payload(payload.get("valor_unitario"))),
    }
    request.session[_ruptura_pedidos_key(empresa)] = pedidos
    request.session.modified = True
    return JsonResponse(
        {
            "sucesso": True,
            "status": "salvo",
            "fornecedor_nome": pedidos[produto_chave]["supplier_name"],
        }
    )


@login_required
@require_POST
def enviar_pedido_ruptura_omie(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    if not usuario_pode_acessar_dashboard(
        request.user,
        empresa,
        "estoque",
        "ruptura-de-estoque",
    ):
        raise Http404("Dashboard nao encontrado.")

    payload = _json_body(request)
    if not isinstance(payload, dict):
        return JsonResponse({"sucesso": False, "erro": "Payload invalido."}, status=400)
    produto_chave = str(payload.get("produto_chave") or "").strip()
    pedidos = _ruptura_pedidos_estado(request, empresa).copy()
    pedido = pedidos.get(produto_chave)
    if not pedido:
        return JsonResponse(
            {"sucesso": False, "erro": "Salve um fornecedor antes de enviar."},
            status=400,
        )
    if pedido.get("status") == "enviado":
        return JsonResponse(
            {
                "sucesso": True,
                "status": "enviado",
                "mensagem": "Pedido ja enviado ao Omie.",
                "numero": pedido.get("omie_numero", ""),
            }
        )

    integracao = IntegracaoOmie.objects.filter(empresa=empresa, ativa=True).first()
    if not integracao:
        return JsonResponse(
            {"sucesso": False, "erro": "Integracao OMIE ativa nao encontrada."},
            status=400,
        )
    if not pedido.get("omie_product_code"):
        return JsonResponse(
            {"sucesso": False, "erro": "Produto sem codigo OMIE para compra."},
            status=400,
        )

    codigo_integracao = f"WEST-RUP-{empresa.pk}-{produto_chave}-{timezone.now():%Y%m%d%H%M%S}"
    try:
        resposta = incluir_pedido_compra_ruptura(
            integracao,
            codigo_integracao=codigo_integracao,
            codigo_fornecedor=pedido["supplier_code"],
            codigo_produto=pedido["omie_product_code"],
            descricao=pedido.get("product_name") or pedido.get("product_code"),
            quantidade=pedido["quantity"],
            valor_unitario=pedido["unit_price"],
            unidade=pedido.get("unit") or "UN",
        )
    except (OmieAPIError, ValueError) as exc:
        return JsonResponse({"sucesso": False, "erro": str(exc)}, status=400)

    pedido.update(
        {
            "status": "enviado",
            "omie_codigo": str(resposta.get("nCodPed") or ""),
            "omie_numero": str(resposta.get("cNumero") or ""),
            "omie_status": str(resposta.get("cDescStatus") or "Pedido enviado ao Omie."),
        }
    )
    pedidos[produto_chave] = pedido
    request.session[_ruptura_pedidos_key(empresa)] = pedidos
    request.session.modified = True
    return JsonResponse(
        {
            "sucesso": True,
            "status": "enviado",
            "mensagem": pedido["omie_status"],
            "numero": pedido["omie_numero"],
        }
    )


@login_required
def exportar_historico_aprovacao_pagamentos(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    if not settings.ENABLE_PAYMENT_APPROVAL_DASHBOARD:
        raise Http404("Dashboard nao encontrado.")
    if not usuario_pode_acessar_dashboard(
        request.user,
        empresa,
        "financeiro",
        "aprovacao-de-pagamentos",
    ):
        raise Http404("Dashboard nao encontrado.")

    periodo_inicio, periodo_fim = _periodo_aprovacao_pagamentos(request)
    historico_inicio, historico_fim = _periodo_historico_aprovacao_pagamentos(
        request,
        periodo_inicio,
        periodo_fim,
    )
    filtros = _filtros_exportacao_aprovacao_pagamentos(request, empresa)
    dados = painel_aprovacao_pagamentos(
        empresa,
        empresas_ids=filtros["empresas_ids"],
        projetos_selecionados=filtros["projetos"],
        categorias_selecionadas=filtros["categorias"],
        periodo_inicio=periodo_inicio,
        periodo_fim=periodo_fim,
        historico_inicio=historico_inicio,
        historico_fim=historico_fim,
    )
    return _resposta_excel_historico_aprovacao_pagamentos(dados)


@login_required
def exportar_faturamento_produtos(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    if not usuario_pode_acessar_dashboard(
        request.user,
        empresa,
        "comercial",
        "faturamento",
    ):
        raise Http404("Dashboard nao encontrado.")

    filtros = _filtros_exportacao_faturamento(request, empresa)
    linhas = linhas_excel_faturamento_produtos(
        empresa,
        filtros["periodo"],
        filtros["data_inicio"],
        filtros["data_fim"],
        filtros["empresas_ids"],
        filtros["projetos"],
        filtros["vendedores"],
    )
    return _resposta_excel_faturamento_produtos(linhas, filtros["periodo"])


@login_required
def exportar_faturamento_servicos(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    if not usuario_pode_acessar_dashboard(
        request.user,
        empresa,
        "comercial",
        "faturamento",
    ):
        raise Http404("Dashboard nao encontrado.")

    filtros = _filtros_exportacao_faturamento(request, empresa)
    linhas = linhas_excel_faturamento_servicos(
        empresa,
        filtros["periodo"],
        filtros["data_inicio"],
        filtros["data_fim"],
        filtros["empresas_ids"],
        filtros["projetos"],
        filtros["vendedores"],
    )
    return _resposta_excel_faturamento_servicos(linhas, filtros["periodo"])


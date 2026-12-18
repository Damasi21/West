"""Persistent budget events; per-user receipts never change another user's bell."""
import logging
from decimal import Decimal
from urllib.parse import urlencode
from django.db.models import Exists, OuterRef
from django.urls import reverse
from django.utils import timezone
from apps.compras.models import BudgetConfiguracaoCompra
from apps.empresas.models import NotificacaoSistema, LeituraNotificacao, SincronizacaoOmie
from apps.empresas.services import empresas_permitidas, usuario_pode_acessar_dashboard
from .budget_services import budget_compras
from .dre_services import _formatar_moeda

logger = logging.getLogger(__name__)
DIMENSOES = {"projeto", "departamento", "categoria"}


def verificar_budget_financeiro(empresa):
    if SincronizacaoOmie.objects.filter(empresa=empresa, status=SincronizacaoOmie.Status.EM_ANDAMENTO,
        recurso__in=[SincronizacaoOmie.Recurso.FINANCEIRO, SincronizacaoOmie.Recurso.COMPLETA]).exists():
        return  # Never emit alerts from a half-imported financial snapshot.
    configuracao = BudgetConfiguracaoCompra.objects.filter(empresa=empresa).first()
    if not configuracao or not empresa.ativa:
        return
    hoje = timezone.localdate()
    for dimensao in configuracao.tipos_selecionados:
        if dimensao not in DIMENSOES:
            continue
        mensal = configuracao.periodicidades_controle.get(dimensao, "anual") == "mensal"
        periodo = f"mes-{hoje:%Y-%m}" if mensal else f"ano-{hoje.year}"
        dados = budget_compras(empresa, periodo, "", "", [empresa.pk], dimensao, area_slug="financeiro")
        alvos = [(False, item["codigo"], item["nome"], item["budget"], item["gasto"]) for item in dados["itens"]]
        alvos.append((True, "", f"Total — {dados['dimensao_rotulo']}", dados["total_budget"], dados["total_gasto"]))
        for total, codigo, nome, limite, gasto in alvos:
            if limite <= 0:
                continue
            percentual = gasto / limite * Decimal("100")
            for limiar in (80, 100):
                if (limiar == 80 and percentual < 80) or (limiar == 100 and percentual <= 100):
                    continue
                texto = "atingiu 80%" if limiar == 80 else "ultrapassou 100%"
                NotificacaoSistema.objects.get_or_create(
                    empresa=empresa, dimensao=dimensao, referencia_codigo=codigo, total=total,
                    inicio=dados["periodo_inicio"], fim=dados["periodo_fim"], limiar=limiar,
                    defaults={"titulo": f"Budget {texto}"[:255], "mensagem":
                        f"{empresa.nome_fantasia or empresa.nome} · {nome}: {_formatar_moeda(gasto)} de {_formatar_moeda(limite)} "
                        f"({percentual:.1f}% consumido) "
                        f"no período de {dados['periodo_inicio']:%d/%m/%Y} a {dados['periodo_fim']:%d/%m/%Y}."},
                )


def verificar_budget_com_seguranca(empresa):
    try:
        verificar_budget_financeiro(empresa)
    except Exception:
        # A notification failure must never turn an otherwise successful sync into an error.
        logger.exception("Falha ao verificar alertas de budget da empresa %s", empresa.pk)


def notificacoes_visiveis(usuario):
    candidatas = empresas_permitidas(usuario).filter(
        pk__in=NotificacaoSistema.objects.values("empresa_id"),
    )
    ids = [e.pk for e in candidatas if usuario_pode_acessar_dashboard(usuario, e, "financeiro", "budget")]
    return NotificacaoSistema.objects.filter(empresa_id__in=ids).select_related("empresa").annotate(
        lida=Exists(LeituraNotificacao.objects.filter(notificacao_id=OuterRef("pk"), usuario=usuario)),
    )


def url_notificacao(notificacao):
    query = {"_filtrar": "1", "periodo": "personalizado", "data_inicio": notificacao.inicio.isoformat(),
             "data_fim": notificacao.fim.isoformat(), "empresa": str(notificacao.empresa_id),
             "budget_dimensao": notificacao.dimensao}
    if not notificacao.total and notificacao.referencia_codigo:
        query[notificacao.dimensao] = f"{notificacao.empresa_id}:{notificacao.referencia_codigo}"
    return reverse("dashboards:dashboard", args=[notificacao.empresa.slug, "financeiro", "budget"]) + "?" + urlencode(query)

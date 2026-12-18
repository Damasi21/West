from datetime import date
from django.core import signing
from django.http import JsonResponse, Http404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache
from apps.compras.models import BudgetLimiteCompra
from apps.empresas.services import obter_empresa_permitida, empresas_permitidas_no_grupo, usuario_pode_acessar_dashboard
from .budget_financeiro_services import detalhes_gastos_financeiros

SALT = "budget-financeiro-detalhes-v1"


def token_detalhes(usuario, empresa, dados, empresas_ids, projetos, departamentos, categorias):
    return signing.dumps({
        "usuario": usuario.pk, "empresa": empresa.pk, "empresas": [int(i) for i in empresas_ids],
        "inicio": dados["periodo_inicio"].isoformat(), "fim": dados["periodo_fim"].isoformat(),
        "dimensao": dados["dimensao"], "projetos": projetos or [],
        "departamentos": departamentos or [], "categorias": categorias or [],
    }, salt=SALT, compress=True)


@login_required
@require_GET
@never_cache
def detalhes(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    if not usuario_pode_acessar_dashboard(request.user, empresa, "financeiro", "budget"):
        raise Http404
    try:
        estado = signing.loads(request.GET.get("token", ""), salt=SALT, max_age=3600)
        destino = int(request.GET.get("empresa", ""))
        pagina = int(request.GET.get("pagina", "1"))
        inicio, fim = date.fromisoformat(estado["inicio"]), date.fromisoformat(estado["fim"])
    except (signing.BadSignature, ValueError, KeyError, TypeError):
        return JsonResponse({"erro": "Atualize o dashboard para consultar os detalhes."}, status=400)
    permitidas = {e.pk for e in empresas_permitidas_no_grupo(request.user, empresa, "financeiro", "budget")}
    if estado.get("usuario") != request.user.pk or estado.get("empresa") != empresa.pk:
        raise Http404
    if destino not in estado.get("empresas", []) or destino not in permitidas:
        raise Http404
    if pagina < 1 or pagina > 100000:
        return JsonResponse({"erro": "Página inválida."}, status=400)
    referencia = request.GET.get("codigo", "")
    limite = BudgetLimiteCompra.objects.filter(empresa_id=destino, tipo_controle=estado["dimensao"], referencia_codigo=referencia).first()
    if not limite:
        raise Http404
    dados = detalhes_gastos_financeiros(inicio, fim, destino, estado["dimensao"], referencia,
        projetos=estado["projetos"], departamentos=estado["departamentos"], categorias=estado["categorias"], pagina=pagina)
    dados["nome"] = limite.referencia_nome or referencia
    dados["periodo"] = f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}"
    return JsonResponse(dados)

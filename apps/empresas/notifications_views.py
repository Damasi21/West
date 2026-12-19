from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.cache import never_cache
from .models import LeituraNotificacao
from .services import obter_empresa_permitida
from apps.dashboards.budget_notifications import notificacoes_visiveis, url_notificacao


@login_required
@require_GET
@never_cache
def listar(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    queryset = notificacoes_visiveis(request.user, empresa)
    novas = queryset.filter(lida=False).count()
    itens = [{"id": n.pk, "titulo": n.titulo, "mensagem": n.mensagem, "lida": n.lida,
              "tom": "danger" if n.limiar == 100 else "warning", "url": url_notificacao(n),
              "data": n.criada_em.isoformat()} for n in queryset.order_by("lida", "-limiar", "-criada_em", "-pk")[:30]]
    return JsonResponse({"nao_lidas": novas, "itens": itens})


@login_required
@require_POST
@never_cache
def marcar_lidas(request, empresa_slug):
    empresa = obter_empresa_permitida(request.user, empresa_slug)
    queryset = notificacoes_visiveis(request.user, empresa).filter(lida=False)
    identificador = request.POST.get("id")
    if identificador:
        try:
            identificador = int(identificador)
        except (ValueError, TypeError):
            return JsonResponse({"erro": "Notificação inválida."}, status=400)
        if not 0 < identificador <= 9223372036854775807:
            return JsonResponse({"erro": "Notificação inválida."}, status=400)
        queryset = queryset.filter(pk=identificador)
        if not notificacoes_visiveis(request.user, empresa).filter(pk=identificador).exists():
            return JsonResponse({"erro": "Notificação não encontrada."}, status=404)
    LeituraNotificacao.objects.bulk_create(
        [LeituraNotificacao(notificacao_id=pk, usuario=request.user) for pk in queryset.values_list("pk", flat=True)],
        ignore_conflicts=True, batch_size=1000,
    )
    return JsonResponse({"ok": True})

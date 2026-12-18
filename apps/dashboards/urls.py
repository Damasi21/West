from django.urls import path

from apps.compras import views as compras_views
from apps.empresas import views as empresas_views

from . import views
from . import budget_views
from .pagamento_nfe_views import nota_pagamento
from .contas_pagar_local_views import cadastrar_conta_pagar_local, listar_contas_pagar_locais, baixar_anexo_conta_local, enviar_contas_pagar_locais


app_name = "dashboards"

urlpatterns = [
    path("financeiro/budget/detalhes/", budget_views.detalhes, name="budget_detalhes"),
    path("parametros/budget/financeiro/", compras_views.parametros_budget, {"area_slug": "financeiro"}, name="budget_financeiro"),
    path("financeiro/contas-a-pagar/locais/enviar/", enviar_contas_pagar_locais, name="enviar_contas_pagar_locais"),
    path("financeiro/contas-a-pagar/cadastrar/", cadastrar_conta_pagar_local, name="cadastrar_conta_pagar_local"),
    path("financeiro/contas-a-pagar/locais/", listar_contas_pagar_locais, name="listar_contas_pagar_locais"),
    path("financeiro/contas-a-pagar/anexos/<int:anexo_id>/", baixar_anexo_conta_local, name="baixar_anexo_conta_local"),
    path(
        "financeiro/aprovacao-de-pagamentos/<int:conta_id>/nota/",
        nota_pagamento,
        name="nota_pagamento",
    ),
    path("", views.home, name="home"),
    path("parametros/", empresas_views.parametros, name="parametros"),
    path("parametros/classificacoes/", empresas_views.classificacoes, name="classificacoes"),
    path(
        "parametros/dre-categorias/",
        empresas_views.dre_categorias,
        name="dre_categorias",
    ),
    path(
        "parametros/categorias/",
        empresas_views.categorias,
        name="categorias",
    ),
    path(
        "parametros/metas/",
        empresas_views.metas,
        name="metas",
    ),
    path(
        "parametros/usuarios/",
        empresas_views.usuarios,
        name="usuarios",
    ),
    path(
        "parametros/logs/",
        empresas_views.controle_logs,
        name="controle_logs",
    ),
    path(
        "parametros/sincronizacao/",
        empresas_views.sincronizacao_omie,
        name="sincronizacao_omie",
    ),
    path(
        "parametros/budget/",
        compras_views.parametros_budget,
        name="budget",
    ),
    path(
        "parametros/dre-categorias/planilha/exportar/",
        empresas_views.exportar_planilha_dre,
        name="exportar_planilha_dre",
    ),
    path(
        "parametros/dre-categorias/padrao/",
        empresas_views.criar_dre_padrao,
        name="criar_dre_padrao",
    ),
    path(
        "parametros/dre-categorias/planilha/importar/",
        empresas_views.importar_planilha_dre,
        name="importar_planilha_dre",
    ),
    path(
        "parametros/categorias/planilha/exportar/",
        empresas_views.exportar_planilha_categorias,
        name="exportar_planilha_categorias",
    ),
    path(
        "parametros/categorias/planilha/importar/",
        empresas_views.importar_planilha_categorias,
        name="importar_planilha_categorias",
    ),
    path(
        "parametros/dre-categorias/reordenar/",
        empresas_views.reordenar_contas_dre,
        name="reordenar_contas_dre",
    ),
    path(
        "parametros/dre-categorias/<int:conta_id>/excluir/",
        empresas_views.excluir_conta_dre,
        name="excluir_conta_dre",
    ),
    path(
        "parametros/omie/sincronizar-clientes/",
        empresas_views.sincronizar_clientes_omie,
        name="sincronizar_clientes_omie",
    ),
    path(
        "parametros/omie/sincronizacoes/<int:sincronizacao_id>/",
        empresas_views.status_sincronizacao_omie,
        name="status_sincronizacao_omie",
    ),
    path(
        "parametros/omie/sincronizacoes/<int:sincronizacao_id>/parar/",
        empresas_views.parar_sincronizacao_omie,
        name="parar_sincronizacao_omie",
    ),
    path(
        "financeiro/aprovacao-de-pagamentos/salvar/",
        views.salvar_aprovacao_pagamentos,
        name="salvar_aprovacao_pagamentos",
    ),
    path(
        "financeiro/aprovacao-de-pagamentos/historico/exportar/",
        views.exportar_historico_aprovacao_pagamentos,
        name="exportar_historico_aprovacao_pagamentos",
    ),
    path(
        "estoque/ruptura-de-estoque/fornecedor/salvar/",
        views.salvar_fornecedor_ruptura,
        name="salvar_fornecedor_ruptura",
    ),
    path(
        "estoque/ruptura-de-estoque/pedido/enviar-omie/",
        views.enviar_pedido_ruptura_omie,
        name="enviar_pedido_ruptura_omie",
    ),
    path(
        "financeiro/fluxo-de-caixa/horizontal/",
        views.fluxo_caixa_horizontal,
        name="fluxo_caixa_horizontal",
    ),
    path(
        "comercial/faturamento/produtos/exportar/",
        views.exportar_faturamento_produtos,
        name="exportar_faturamento_produtos",
    ),
    path(
        "comercial/faturamento/servicos/exportar/",
        views.exportar_faturamento_servicos,
        name="exportar_faturamento_servicos",
    ),
    path("<slug:area_slug>/", views.area, name="area"),
    path(
        "<slug:area_slug>/<slug:dashboard_slug>/",
        views.dashboard,
        name="dashboard",
    ),
]
